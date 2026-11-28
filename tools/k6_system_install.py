"""Packed, build-bound system bank provisioning. CRC is integrity, not authentication."""
import hashlib
import struct
from modem import k6mod, lz4

BASE, END, SECTOR = 0x19C000, 0x200000, 4096
PAYLOAD=BASE+SECTOR
BEGIN, ERASE, STAGE, DATA, COMMIT, FINISH = range(0x80,0x86)


def _raw_page(image, build, cap):
    """Validate a raw or packed page envelope; return its original K6S bytes."""
    if not 46<=len(image)<=cap:
        raise ValueError('system page exceeds arena')
    if image[:4] not in (b'K6S\x01',b'K6Z\x01') or image[13:16]!=b'\x03\0\0' or image[6:8]!=b'\0\0' or int.from_bytes(image[4:6],'little')+24!=len(image):
        raise ValueError('invalid system envelope')
    if image[-16:-8]!=build or image[-8:]!=k6mod.image_tag(None,image[:-8]):
        raise ValueError('system page CRC or build mismatch')
    if image[:3]==b'K6Z':
        raw_n=int.from_bytes(image[20:22],'little')
        if image[18]==19 or not 46<=raw_n<=cap-len(image):
            raise ValueError('packed system page exceeds disjoint arena')
        raw=lz4.decompress(image[22:-16],raw_n)
        if raw[:3]!=b'K6S' or raw[16:20]!=image[16:20]:
            raise ValueError('packed system page identity mismatch')
        return _raw_page(raw,build,cap)
    return image


def compress_page(image, cap=8192):
    """Keep a compressed page only if it is smaller and both buffers fit.
    K6Z is distinct from the user library's existing module flag namespace.
    """
    image=bytes(image)
    build=image[-16:-8]
    raw=_raw_page(image,build,cap)
    if raw!=image or image[18]==19:
        return image
    body=image[16:20]+struct.pack('<H',len(image))+lz4.compress(image)+build
    header=bytearray(image[:16]);header[2]=ord('Z')
    struct.pack_into('<H',header,4,len(body))
    packed=bytes(header)+body
    packed+=k6mod.image_tag(None,packed)
    if len(packed)>=len(image) or len(packed)+len(image)>cap:
        return image
    assert _raw_page(packed,build,cap)==image
    return packed

def pack(firmware, images, arena):
    from k6_build_identity import image_build_id
    build=bytes.fromhex(image_build_id(firmware));pages={}
    if isinstance(images,(bytes,bytearray)):images=[images]
    for image in images:
        image=bytes(image)
        raw=_raw_page(image,build,min(arena,8192))
        magic,id,functions=struct.unpack_from('<HBB',raw,16)
        if magic!=0x504b or not id or not functions or id in pages or len(raw)<42+4*functions:raise ValueError('invalid or duplicate page ID')
        pages[id]=image
    pos=PAYLOAD;bank=bytearray(b'\xff'*(END-BASE));bank[:12]=b'KSD1'+build
    for id,image in sorted(pages.items()):
        if pos+len(image)>END:raise ValueError('system bank full')
        struct.pack_into('<II',bank,16+8*id,pos,len(image));bank[pos-BASE:pos-BASE+len(image)]=image;pos+=(len(image)+3)&~3
    return build,sorted(pages.items()),bytes(bank)


def install(cable,firmware,images,*,log=print):
    from k6_install import InstallError
    caps=cable.capabilities();build,pages,bank=pack(firmware,images,cable.info()['arena'])
    if not caps.get('cable_only') or caps.get('build_id')!=build.hex():raise InstallError('system bank requires matching cable-only firmware')
    def command(cmd,addr=0,data=b'',expected=0):
        reply=cable.call(cmd,addr,data)
        if len(reply)!=4 or struct.unpack('<i',reply)[0]!=expected:raise InstallError(f'system bank command {cmd:#x} at {addr} failed: {reply.hex()}')
    command(BEGIN,data=build)
    for sector in range((END-BASE)//SECTOR):command(ERASE,sector)
    log('  system bank erased and verified')
    for id,image in pages:
        command(STAGE,id,struct.pack('<H',len(image)))
        for off in range(0,len(image),64):
            chunk=image[off:off+64];command(DATA,off,chunk,off+len(chunk))
        command(COMMIT,id,expected=len(image))
        log(f'  system page {id} verified ({len(image)} B, SHA256 {hashlib.sha256(image).hexdigest()})')
    command(FINISH);log('  packed directory activated');cable.end()
