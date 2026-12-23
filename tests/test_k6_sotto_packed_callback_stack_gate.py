"""Pure regression gates for the instrumented linked KUL2 lookup stack."""
import pytest
from tools.k6_sotto_voice_module_smoke_arm_gate import qualify_packed_callback_stack


def observation(low,*,present=True):
    d={'post_boot_tb_invalidated':True,
       'callback_page_bottom':'0x20001048',
       'calls':{'kl_locate':1,'k6_crc32':3},
       'min_sp':{'kl_locate':0x200013e0,'k6_crc32':low}}
    if present:
        d['calls']['ku_locate_ro']=1
        d['min_sp']['ku_locate_ro']=low+16
    return d


def test_passes_real_v13_624_byte_minimum():
    d=observation(0x200012b8)
    assert qualify_packed_callback_stack(d)==624
    assert d['kul2_lookup_stack_pass']


def test_refuses_v12_stack_underflow():
    d=observation(0x20000ed8)
    with pytest.raises(RuntimeError,match='callback stack margin'):
        qualify_packed_callback_stack(d)
    assert d['kul2_lookup_stack_margin_bytes']==-368
    assert not d['kul2_lookup_stack_pass']


def test_refuses_old_caller_without_small_stack_lookup():
    with pytest.raises(RuntimeError,match='not executed'):
        qualify_packed_callback_stack(observation(0x200012b8,present=False))


def test_refuses_no_translation_cache_invalidation():
    d=observation(0x200012b8)
    d['post_boot_tb_invalidated']=False
    with pytest.raises(RuntimeError,match='not instrumented'):
        qualify_packed_callback_stack(d)


def test_refuses_later_regression_below_floor():
    with pytest.raises(RuntimeError,match='below 256 B floor'):
        qualify_packed_callback_stack(observation(0x20001108))


def test_bounded_sustained_pdm_fixture_repeats_exactly():
    from tools.k6_sotto_voice_module_smoke_arm_gate import sustained_fixture_groups
    from tools.k6_sotto_voice_continuous_arm_gate import fixture_groups
    single=fixture_groups()
    assert len(single)==4096
    assert sustained_fixture_groups(512)==single
    assert sustained_fixture_groups(1024)==single*2
    assert len(sustained_fixture_groups(2048))==2048*8
    assert len(sustained_fixture_groups(32768))==32768*8
    assert len(sustained_fixture_groups(32769))==32769*8
    with pytest.raises(ValueError):sustained_fixture_groups(240001)
    with pytest.raises(ValueError):sustained_fixture_groups(0)


def test_staged_fixture_includes_silence_quiet_noise_loud_and_mixed():
    from tools.k6_sotto_voice_module_smoke_arm_gate import sustained_fixture_groups
    a=sustained_fixture_groups(512,'staged')
    b=sustained_fixture_groups(512,'staged')
    assert a==b and len(a)==4096
    import numpy as np
    seg=np.frombuffer(a,dtype=np.uint8)
    edges=[len(seg)*i//5 for i in range(6)]
    groups=[seg[edges[i]:edges[i+1]] for i in range(5)]
    assert set(groups[0])=={32}  # silence
    assert len(set(groups[1]))>=4 and max(groups[1])<=35
    assert len(set(groups[2]))>=15  # noise
    assert min(groups[3])<=3 and max(groups[3])>=61  # near saturation
    assert len(set(groups[4]))>=15
    assert all(0<=v<=64 for v in seg)
    with pytest.raises(ValueError):sustained_fixture_groups(512,'unknown')


def test_pdm_gpio_lut_is_exact_legacy_fixture():
    from tools.k6_sotto_voice_module_smoke_arm_gate import gpio_payload_lut
    lut=gpio_payload_lut()
    for group in (0,1,3,11,63,64,79,129):
        for count in (0,1,8,31,32,33,48,63,64):
            actual=lut[count][(group*11)&63]
            old=bytes(2 if (i*17+group*11)%64<count else 0 for i in range(64))
            assert actual==old


def test_foreground_jitter_profile_remains_bounded():
    from tools.k6_sotto_voice_module_smoke_arm_gate import foreground_quantum
    assert all(256<=foreground_quantum(i,'jitter')<=4096 for i in range(128))
    assert foreground_quantum(19,'steady')==1024
    with pytest.raises(ValueError):foreground_quantum(0,'bad')


def test_inferred_physical_clock_profile_is_opt_in_and_deterministic():
    from tools.k6_sotto_voice_module_smoke_arm_gate import sustained_fixture_groups
    x=sustained_fixture_groups(512,'staged',93050)
    assert x==sustained_fixture_groups(512,'staged',93050)
    assert x!=sustained_fixture_groups(512,'staged',87260)
    assert len(x)==4096
    with pytest.raises(ValueError):sustained_fixture_groups(512,'staged',200000)
    with pytest.raises(ValueError):sustained_fixture_groups(512,'staged',79999)


def test_long_virtual_fsk_rx_scratch_is_bounded_emulator_only():
    import inspect
    from tools.k6_fsk_emulator_replay import receive
    assert inspect.signature(receive).parameters['scratch_bytes'].default==4096
    source=inspect.getsource(receive)
    assert "if not 4096<=scratch_bytes<=16384 or scratch_bytes%4:" in source
    assert "scratch=scratch_bytes" in source
    from tools.k6_sotto_voice_module_smoke_arm_gate import run
    assert "scratch_bytes=16384 if source_halves>32768 else 4096" in inspect.getsource(run)


def test_virtual_rx_rejects_out_of_bounds_scratch_without_constructing_an_emulator():
    from tools.k6_fsk_emulator_replay import receive
    for invalid in (0,1024,4092,4097,16385,65536):
        with pytest.raises(ValueError,match='scratch'):
            receive(None,tune=439500000,duration=1,frame_bytes=66,scratch_bytes=invalid)
    # Exactly 4KiB retains 61-frame behavior by default, while the optional
    # 16KiB emulator backing region can hold 247 independent 66-byte frames.
    assert (4096-20)//66==61
    assert (16384-20)//66==247


def test_inlined_packed_lookup_requires_source_crc_magic_and_bounded_frame(tmp_path):
    from tools.k6_sotto_voice_module_smoke_arm_gate import classify_compiled_kul2_locator
    source=tmp_path/'k6_lib.c'
    source.write_text('return ku_locate_ro(fl,(unsigned)slot,addr,len);\n')
    inline='''08010000 <kl_locate>:
 8010000: b5f0 push {r4, r5, r6, r7, lr}
 8010002: b0bd sub sp, #0xf4
 8010010: f7ff bl 0x8010800 <k6_crc32>
 8010100: 4b 55 4c 32 .word 0x324c554b

'''
    assert classify_compiled_kul2_locator(inline,source_c=source)=='packed-ro-inline'
    for mutation in (inline.replace('0x324c554b','0x12345678'),
                     inline.replace('<k6_crc32>','<unsafe_crc>'),
                     inline.replace('#0xf4','#0x600')):
        with pytest.raises(RuntimeError,match='not bounded'):
            classify_compiled_kul2_locator(mutation,source_c=source)
    source.write_text('return ku_open(&dir,fl);')
    with pytest.raises(RuntimeError,match='not bounded'):
        classify_compiled_kul2_locator(inline,source_c=source)


def test_inline_validator_refuses_big_ku_dir_stack_or_legacy_fixed(tmp_path):
    from tools.k6_sotto_voice_module_smoke_arm_gate import classify_compiled_kul2_locator
    source=tmp_path/'src.c'
    source.write_text('return ku_locate_ro(fl,(unsigned)slot,addr,len);\n')
    old='''08010000 <kl_locate>:
 8010000: bl 0x8010500 <ku_open>
 801000a: bl 0x8010600 <ku_lookup>

'''
    with pytest.raises(RuntimeError,match='Unsafe legacy'):
        classify_compiled_kul2_locator(old,source_c=source)
    fixed='''08010000 <kl_locate>:
 8010000: movs r0, #0x0

'''
    assert classify_compiled_kul2_locator(fixed,source_c=source)=='fixed-slot'


def test_inlined_kul2_stack_qualifies_only_after_dynamic_crc_trace():
    d=observation(0x200012b8,present=False)
    d['compiled_kul2_locator_mode']='packed-ro-inline'
    assert qualify_packed_callback_stack(d,locator_mode='packed-ro-inline')==624
    assert d['kul2_lookup_stack_pass']
    d.pop('compiled_kul2_locator_mode')
    with pytest.raises(RuntimeError,match='source/linked CRC proof missing'):
        qualify_packed_callback_stack(d,locator_mode='packed-ro-inline')
    d['compiled_kul2_locator_mode']='packed-ro-inline'
    d['calls']['k6_crc32']=0
    with pytest.raises(RuntimeError,match='not executed'):
        qualify_packed_callback_stack(d,locator_mode='packed-ro-inline')
    with pytest.raises(RuntimeError,match='Unsupported KUL2 locator'):
        qualify_packed_callback_stack(d,locator_mode='fixed-slot')
