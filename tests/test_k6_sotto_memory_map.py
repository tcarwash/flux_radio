"""Host-only RAM accounting tests; no serial or RF."""
from tools.k6_sotto_memory_map import analyze,parse_symbols
import pytest


def fixture():
    sizes=[('APP_SLOT',0x2000012c,2928),('RX_RING',0x20000d90,336),
      ('MOD_SCREEN',0x20000c9c,200),('MIC_RESULT_BASE64',0x20000100,44),
      ('MODULE_PAGE_BUFFER_STORAGE',0x20001330,1152),
      ('K6MB_BUS',0x20001034,708),('MENU',0x200017b0,419),
      ('arena5ARENA',0x2000195c,14976)]
    return parse_symbols('\n'.join(f'{addr:08x} {size:08x} b module::{name}'
                     for name,addr,size in sizes))


def test_actual_layout_shortfalls_reproduced():
    x=analyze({'arena_bytes':14976,'stack_reservation':2780,'ram0_free':84},fixture())
    assert x['stack_shortfall_bytes']==1316
    assert x['ram0_shortfall_bytes']==172
    assert x['other_main_ram_statics_bytes']==2668
    assert x['status']=='BLOCKED'
    assert x['major_main_static_bytes']=={'MODULE_PAGE_BUFFER_STORAGE':1152,
                                         'K6MB_BUS':708,'MENU':419}
    assert x['module_page_buffer_can_be_freed_without_replacement'] is False
    assert x['radio_flash_authorized'] is False


def test_symbol_inventory_refuses_incomplete_or_changed_location():
    with pytest.raises(ValueError,match='No linked'):
        parse_symbols('20001028 000002c4 b module::K6MB_BUS')
    data=fixture();data['K6MB_BUS']['address']='0x20000230'
    with pytest.raises(ValueError,match='does not match explicit voice_lab'):
        analyze({'arena_bytes':14976,'stack_reservation':2780,'ram0_free':84},data)


def test_qualified_geometry_still_does_not_authorize_flash():
    x=analyze({'arena_bytes':14976,'stack_reservation':4300,'ram0_free':310},fixture())
    assert x['status']=='LAYOUT_MARGIN_PASS_ONLY'
    assert x['radio_flash_authorized'] is False
    assert x['actual_runtime_stack_qualified'] is False


def test_voice_lab_explicitly_requires_original_mailbox_abi_and_new_location():
    m=fixture()
    m['K6MB_BUS']['address']='0x200009d8'
    m['MIC_RESULT_BASE64']['address']='0x20005188'
    m['APP_SLOT']['bytes']=2064
    current={'arena_bytes':14976,'stack_reservation':3448,'ram0_free':280}
    x=analyze(current,m,voice_lab=True)
    assert x['status']=='BLOCKED' and x['stack_shortfall_bytes']==648
    assert x['ram0_shortfall_bytes']==0
    assert x['packet_mailbox_ram0'] and x['voice_lab']
    assert x['major_main_static_bytes']=={'MODULE_PAGE_BUFFER_STORAGE':1152,'MENU':419}
    with pytest.raises(ValueError,match='explicit voice_lab'):
        analyze(current,m)
    m['K6MB_BUS']['bytes']=704
    with pytest.raises(ValueError,match='708-byte'):
        analyze(current,m,voice_lab=True)
