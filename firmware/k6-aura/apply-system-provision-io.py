#!/usr/bin/env python3
"""Add checked, research-only NOR mutation primitives; legacy paths unchanged."""
from pathlib import Path
p=Path(__file__).parent/'build/aura-fd6818b-port/src/drivers/norflash.rs'
s=p.read_text()
anchor='    /// `addr` and `data` together must not cross a page boundary.'
new='''    // Research provisioning uses only checked transfers and bounded busy polling.
    // Keep CS deasserted even after any failed transfer.
    #[cfg(k6_live_system_research)]
    #[inline(never)]
    fn checked_command(&mut self, prefix: &[u8], data: &[u8])->bool {
        self.cs_low();
        let ok=prefix.iter().chain(data).all(|&b|self.spi.try_transfer_byte(b).is_some());
        self.cs_high();
        ok
    }
    #[cfg(k6_live_system_research)]
    #[inline(never)]
    fn checked_ready(&mut self)->bool {
        for _ in 0..BUSY_POLL_LIMIT {
            self.cs_low();
            let status=self.spi.try_transfer_byte(CMD_READ_STATUS1)
                .and_then(|_|self.spi.try_transfer_byte(0));
            self.cs_high();
            match status {Some(s) if s & STATUS_BUSY_BIT==0=>return true,
                Some(_)=>{},None=>return false}
        }
        false
    }
    #[cfg(k6_live_system_research)]
    pub(crate) fn checked_mutate(&mut self, addr:u32, data:&[u8])->bool {
        let command=if data.is_empty(){
            if addr&4095!=0{return false;}CMD_ERASE_SECTOR_4K
        }else{
            if (addr as usize&255)+data.len()>PAGE_SIZE{return false;}CMD_PAGE_PROGRAM
        };
        self.checked_ready() &&
            self.checked_command(&[CMD_WRITE_ENABLE],&[]) &&
            self.checked_command(&[command,(addr>>16) as u8,(addr>>8) as u8,addr as u8],data) &&
            self.checked_ready()
    }

'''
if new not in s:
    assert s.count(anchor)==1
    p.write_text(s.replace(anchor,new+anchor,1))
