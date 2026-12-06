#!/usr/bin/env python3
"""READ-ONLY full-Flux-to-Sotto SRAM feasibility evidence. NEVER authorizes flash.

Compare a *real linked full-feature* K6 ELF/image with a separately linked,
reduced-feature voice-lab ELF/image, rather than assuming the voice-lab's
attractive RAM/flash numbers also apply to a normal firmware build. This is
an upper-bound resource calculation, not an invented combined firmware.
Do not trade away Designer, Scan, Data, or native Inbox without approval.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import sys
if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from tools.k6_ram0_audit import audit

FLASH_LIMIT=122_880
FLASH_RESERVE=512
RAM0_FREE_FLOOR=256
STACK_FLOOR=4096
VOICE_ARENA_REQUIRED=14_976
FEATURES=('base','designer','scan','data','native_inbox','tim17_led',
          'settings','catalog','remote_ui','packed_library')


def feasibility(full:dict,full_bytes:int,voice:dict,voice_bytes:int)->dict:
    """Conservative SRAM gap with no assumptions about possible future code.

    Main-stack slack can directly enlarge the arena. RAM0 spare is a second,
    speculative *maximum* if compatible main SRAM state is relocated into
    protected RAM0; this is NOT an allocation plan or a proven overlay.
    """
    for label,mem in (('full',full),('voice',voice)):
        if not isinstance(mem,dict) or any(type(mem.get(k)) is not int for k in
          ('arena_bytes','stack_reservation','ram0_free')):
            raise ValueError(f'{label} RAM layout must contain integer linker-audited fields')
        if (mem['arena_bytes']<=0 or mem['stack_reservation']<=0 or
            not 0<=mem['ram0_free']<=3840):
            raise ValueError(f'{label} RAM layout is invalid')
    if (type(full_bytes) is not int or type(voice_bytes) is not int or
        not 1<=full_bytes<=FLASH_LIMIT or not 1<=voice_bytes<=FLASH_LIMIT):
        raise ValueError('Image size must fit the physical 120-KiB MCU image region')
    if full['arena_bytes'] not in (11776,12800):
        raise ValueError('Full-feature source must use the normal bounded 11776/12800-byte arena')
    if voice['arena_bytes']!=VOICE_ARENA_REQUIRED:
        raise ValueError('Voice-lab source lacks the exact qualified 14976-byte arena')
    additional=VOICE_ARENA_REQUIRED-full['arena_bytes']
    stack_slack=max(0,full['stack_reservation']-STACK_FLOOR)
    naive_stack=full['stack_reservation']-additional
    still_needed=max(0,STACK_FLOOR-naive_stack)
    protected_spare=max(0,full['ram0_free']-RAM0_FREE_FLOOR)
    remaining=max(0,still_needed-protected_spare)
    # The large Sotto image omits other features; size difference is NEVER a
    # substitute for measuring a linker-built combined full configuration.
    headroom=FLASH_LIMIT-full_bytes
    reserve_for_new_code=max(0,headroom-FLASH_RESERVE)
    blocked=(naive_stack<STACK_FLOOR or full['ram0_free']<RAM0_FREE_FLOOR
             or headroom<FLASH_RESERVE or voice['stack_reservation']<STACK_FLOOR
             or voice['ram0_free']<RAM0_FREE_FLOOR)
    return {
      'schema':1,'read_only':True,'flash_authorized':False,
      'combined_full_feature_sotto_firmware_built':False,
      'source_full_feature_set_required':list(FEATURES),
      'source_full_feature_identity':'separately declared; not inferred from linker symbols',
      'full_feature_profile':{'arena_bytes':full['arena_bytes'],
         'stack_reservation':full['stack_reservation'],
         'protected_ram0_free':full['ram0_free'],
         'image_bytes':full_bytes,'flash_headroom':headroom},
      'offline_voice_profile':{'arena_bytes':voice['arena_bytes'],
         'stack_reservation':voice['stack_reservation'],
         'protected_ram0_free':voice['ram0_free'],'image_bytes':voice_bytes,
         'reduced_feature_scope':True},
      'voice_arena_required_bytes':VOICE_ARENA_REQUIRED,
      'extra_arena_needed_bytes':additional,
      'stack_if_only_arena_grows_bytes':naive_stack,
      'main_stack_floor_bytes':STACK_FLOOR,
      'directly_available_stack_slack_bytes':stack_slack,
      'stack_bytes_to_reclaim_for_full_features':still_needed,
      'protected_ram0_free_floor_bytes':RAM0_FREE_FLOOR,
      'max_theoretical_ram0_relocation_bytes':protected_spare,
      'minimum_unaccounted_sram_bytes_after_ideal_ram0_relocation':remaining,
      'flash_minimum_reserve_bytes':FLASH_RESERVE,
      'flash_bytes_available_for_added_host_services_without_replacement':reserve_for_new_code,
      'incremental_combined_api28_31_flash_bytes':'not measured; cannot subtract dissimilar builds',
      'status':'BLOCKED' if blocked else 'NOT_QUALIFIED',
      'reason':'Combined full-Flux/Sotto feature parity has not been linked or qualified; '
               'do not flash a reduced catalog image or lower any floor.'}


def candidate_assessment(memory:dict,image_bytes:int,*,native_inbox_present:bool)->dict:
    """One linked combined host is not qualified by size alone.

    The caller explicitly declares native Inbox status. Preserving *other*
    feature behavior and verifying native radio timing are separate gates.
    """
    if type(native_inbox_present) is not bool:
        raise ValueError('Candidate native Inbox feature must be explicitly declared')
    if type(image_bytes) is not int or image_bytes<=0:
        raise ValueError('Invalid diagnostic candidate firmware size')
    for k in ('arena_bytes','stack_reservation','ram0_free'):
        if type(memory.get(k)) is not int:raise ValueError('Incomplete candidate RAM0 linked audit')
    problems=[]
    if memory['arena_bytes']!=VOICE_ARENA_REQUIRED:
        problems.append('Sotto encoder missing 14,976-byte runtime arena')
    if memory['stack_reservation']<STACK_FLOOR:
        problems.append(f'Actual main stack below 4KiB by {STACK_FLOOR-memory["stack_reservation"]} bytes')
    if memory['ram0_free']<RAM0_FREE_FLOOR:
        problems.append('Protected RAM0 safety reserve below 256 bytes')
    if image_bytes>FLASH_LIMIT:
        problems.append(f'Firmware overflows application flash by {image_bytes-FLASH_LIMIT} bytes')
    elif FLASH_LIMIT-image_bytes<FLASH_RESERVE:
        problems.append('Firmware flash spare falls below 512-byte lab reserve')
    if not native_inbox_present:
        problems.append('Native Inbox omitted: not a full-feature Flux replacement')
    return {'status':'BLOCKED' if problems else 'NOT_QUALIFIED',
            'flash_authorized':False,'full_feature_parity_verified':False,
            'linked_candidate':True,'native_inbox_present':native_inbox_present,
            'candidate_image_bytes':image_bytes,'flash_headroom_bytes':FLASH_LIMIT-image_bytes,
            'module_arena_bytes':memory['arena_bytes'],
            'main_stack_reserve_bytes':memory['stack_reservation'],
            'main_stack_shortfall_bytes':max(0,STACK_FLOOR-memory['stack_reservation']),
            'protected_ram0_free_bytes':memory['ram0_free'],
            'problems':problems}


def matched_elf_image(elf:Path,image:Path)->tuple[int,str]:
    """Refuse comparing an ELF against a stale, unrelated firmware image."""
    if not elf.is_file() or not image.is_file():
        raise FileNotFoundError('Missing actual linked ELF or firmware image')
    with tempfile.TemporaryDirectory(prefix='k6-sotto-feature-parity-') as folder:
        binary=Path(folder)/'link-extracted.bin'
        subprocess.run(['llvm-objcopy','-O','binary',str(elf),str(binary)],
                       check=True,timeout=30,capture_output=True)
        if binary.read_bytes()!=image.read_bytes():
            raise ValueError('Linked ARM ELF does not match supplied firmware image')
    return image.stat().st_size,hashlib.sha256(image.read_bytes()).hexdigest()


def report(full_elf:Path,full_image:Path,voice_elf:Path,voice_image:Path,
           *,candidate_elf:Path|None=None,candidate_image:Path|None=None,
           candidate_no_inbox:bool=False)->dict:
    fb,fsha=matched_elf_image(full_elf,full_image)
    vb,vsha=matched_elf_image(voice_elf,voice_image)
    full=audit(str(full_elf),mode='stack')
    voice=audit(str(voice_elf),mode='1')
    result=feasibility(full,fb,voice,vb)
    result['full_feature_image_sha256']=fsha
    result['offline_voice_image_sha256']=vsha
    result['full_feature_elf']=str(full_elf)
    result['offline_voice_elf']=str(voice_elf)
    result['matched_linked_elf_and_image']=True
    result['hardware_accessed']=False
    if candidate_elf is not None or candidate_image is not None:
        if candidate_elf is None or candidate_image is None or not candidate_no_inbox:
            raise ValueError('Diagnostic candidate requires paired ELF/image and explicit --candidate-no-inbox flag')
        cb,csha=matched_elf_image(candidate_elf,candidate_image)
        cmem=audit(str(candidate_elf),mode='1')
        result['diagnostic_combined_no_inbox']=candidate_assessment(cmem,cb,native_inbox_present=False)
        result['diagnostic_combined_no_inbox']['image_sha256']=csha
        result['diagnostic_combined_no_inbox']['elf']=str(candidate_elf)
        # Do not let the diagnostic's reduced feature scope promote parity.
        result['status']='BLOCKED'
    return result


def main()->None:
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('full-elf','full-image','voice-elf','voice-image','json-out'):
        p.add_argument('--'+key,required=True,type=Path)
    p.add_argument('--candidate-elf',type=Path)
    p.add_argument('--candidate-image',type=Path)
    p.add_argument('--candidate-no-inbox',action='store_true',
                   help='Explicitly mark a linked candidate that omits user-required native Inbox')
    args=p.parse_args()
    if args.json_out.exists():p.error('Refuse to overwrite qualification evidence')
    result=report(args.full_elf,args.full_image,args.voice_elf,args.voice_image,
                  candidate_elf=args.candidate_elf,candidate_image=args.candidate_image,
                  candidate_no_inbox=args.candidate_no_inbox)
    args.json_out.parent.mkdir(parents=True,exist_ok=True)
    with args.json_out.open('x') as fp:json.dump(result,fp,indent=2,sort_keys=True)
    print(json.dumps(result,indent=2,sort_keys=True))
    # Even a resource fit is NOT a linked parity build or flash approval.
    raise SystemExit(3)

if __name__=='__main__':main()
