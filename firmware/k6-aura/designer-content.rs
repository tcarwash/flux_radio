#[cfg(k6_designer)]
#[inline(never)]
pub(super) fn draw_flat_widget<D:DrawTarget<Color=BinaryColor>>(
    lcd:&mut D,app:&app::App,w:&[u8;5],theme:&super::theme_reader::Theme,battery:&[u8;24],meter:&[u8;72],meter_on:bool,font:&[u8;132],modes:&[[&str;8];2],
){
    let tx=app.is_transmitting();
    let source=w[0];let x=i32::from(w[1]);let y=i32::from(w[2]);
    let Some((width,height))=super::theme_reader::widget_size(source,w[3]) else{return;};
    if w[4]&1!=0 && !matches!(source,9|14|15..=28) {lcd.fill_solid(&Rectangle::new(Point::new(x,y),Size::new(u32::from(width),u32::from(height))),BinaryColor::Off).ok();}
    let p=Point::new(x,y+FONT_5X8.baseline as i32);
    let mut line:TextBuf<20>=TextBuf::new();
    match source {
        0=>{
            if tx {
                let secs=app.tx_elapsed_seconds();
                super::decimal_field(&mut line,(secs / 60) as u32,2,b'0'); let _=line.write_str(":"); super::decimal_field(&mut line,(secs % 60) as u32,2,b'0');
                designer_small(lcd,line.as_str(),p);
                return;
            }
            let c=&app.settings().aprs_callsign;
            let len=c.iter().position(|&b|b==0).unwrap_or(6).min(6);
            if let Ok(s)=crate::out::display_text(&c[..len]){designer_small(lcd,s,p);}
        }
        32|33=>{let side=usize::from(source-32);if app.side_is_channel_mode(side){designer_small(lcd,app.side_name_str(side),p);}}
        29=>{if !tx && app.power_save_active(){designer_small(lcd,"PS",p);}}
        30=>{if app.vox_enabled(){designer_small(lcd,"VX",p);}}
        31=>{if app.is_key_locked(){designer_small(lcd,"LK",p);}}
        1=>{if !tx && app.dual_standby_enabled(){designer_small(lcd,"DW",p);}}
        2=>{
            if theme.has_battery {designer_bitmap(lcd,battery,17,Point::new(x,y));}
            else {super::icons::draw_battery(lcd,x+17,y,app.battery_bars()+2);}
        }
        3=>{if tx {designer_small(lcd,"MIC",p);}else if app.audio_open(){
            format_rssi_line(app, &mut line);
            designer_small(lcd,line.as_str(),p);
        }}
        4=>{if meter_on {designer_bitmap(lcd,meter,65,Point::new(x,y));}}
        9|14|15..=28=>{
            let (side,field)=match source {9=>(0,0),14=>(1,0),15..=21=>(0,usize::from(source-14)),_=>(1,usize::from(source-21))};
            let label=modes[side][field];
            // Empty conditional fields neither draw nor erase their neighbors.
            if !label.is_empty(){
                if w[4]&1!=0 {lcd.fill_solid(&Rectangle::new(Point::new(x,y),Size::new((label.len()*4) as u32,6)),BinaryColor::Off).ok();}
                Text::new(label,Point::new(x,y+FONT_4X6.baseline as i32),MonoTextStyle::new(&FONT_4X6,BinaryColor::On)).draw(lcd).ok();
            }
        }
        5..=14=>{
            let side=usize::from((source-5)/5);
            match (source-5)%5 {
                0=>{if app.master_index()==side{
                    if theme.marker!=[0;8]{designer_bitmap(lcd,&theme.marker,7,Point::new(x,y));}
                    else{designer_small(lcd,">",p);}
                }}
                1=>{
                    let state=if tx {if app.master_index()==side {"TX"}else{""}}else if app.watching_index()==side && (app.is_monitor()||app.rssi_open()) && app.rx_blink_on(){"RX"}else if app.last_signal_side()==Some(side){">>"}else{""};
                    designer_small(lcd,state,p);
                }
                2 if app.master_index()==side && app.channel_input_len()!=0=>{
                    format_designer_entry(&mut line,app,false);
                    designer_small(lcd,line.as_str(),p);
                }
                2=>{
                    if app.side_is_channel_mode(side){
                        line.write_char('M').ok();
                        super::decimal_field(&mut line,app.side_channel_num(side) as u32,1,b'0');
                        designer_small(lcd,line.as_str(),p);
                    } else {
                        designer_small(lcd,"VFO",p);
                    }
                }
                3=>{
                    let entry=app.master_index()==side && app.freq_input_len()!=0;
                    let freq_hz=if tx && app.master_index()==side {app.side_tx_freq_hz(side)}else{app.side_freq_hz(side)};
                    let channel_name=app.side_name_str(side);
                    let show_name=!theme.separate_names && app.side_is_channel_mode(side) && !channel_name.is_empty()
                        && app.channel_display_mode()!=app::ChannelDisplayMode::Frequency;
                    if show_name {
                        let shown=channel_name.get(..channel_name.len().min(12)).unwrap_or(channel_name);
                        designer_small(lcd,shown,p);
                        if app.channel_display_mode()==app::ChannelDisplayMode::NameFreq {
                            format_designer_frequency(&mut line,freq_hz);
                            designer_small(lcd,line.as_str(),Point::new(p.x,p.y+8));
                        }
                    } else if w[3]==0 && !entry{draw_frequency_at(lcd,freq_hz,y+PROFONT_14_POINT.baseline as i32,x-44);}
                    else{
                        if entry {format_designer_entry(&mut line,app,true);}
                        else {format_designer_frequency(&mut line,freq_hz);}
                        if w[3]==2 {
                            for (i,ch) in line.as_str().bytes().enumerate(){
                                // Theme fonts carry only digits and the point.
                                if ch==b'-' {lcd.fill_solid(&Rectangle::new(Point::new(x+8*i as i32+1,y+5),Size::new(6,2)),BinaryColor::On).ok();}
                                let glyph=match ch {b'0'..=b'9'=>usize::from(ch-b'0'),b'.'=>10,_=>continue};
                                let at=glyph*12;
                                designer_bitmap(lcd,&font[at..at+12],8,Point::new(x+8*i as i32,y));
                            }
                        }else{
                            let face=if w[3]==0 {&PROFONT_14_POINT}else{&FONT_6X10};
                            Text::new(line.as_str(),Point::new(x,y+face.baseline as i32),MonoTextStyle::new(face,BinaryColor::On)).draw(lcd).ok();
                        }
                    }
                }
                _=>{}
            }
        }
        _=>{}
    }
}

#[cfg(k6_designer)]
#[inline(never)]
fn format_designer_frequency(line:&mut TextBuf<20>,hz:u32){super::frequency_field(line,hz/1_000_000,(hz%1_000_000)/10,5);}

// Partly typed entry: "145.2--" for a frequency, "M-12" for a channel.
#[cfg(k6_designer)]
#[inline(never)]
fn format_designer_entry(line:&mut TextBuf<20>,app:&app::App,freq:bool){
    let (len,count)=if freq {(app.freq_input_len(),6)}else{line.write_char('M').ok();(app.channel_input_len(),3)};
    // Frequencies fill from the left, channel numbers from the right.
    let pad=if freq {0}else{count-len.min(count)};
    for pos in 0..count {
        if pos==3 {line.write_char('.').ok();}
        let ch=if pos>=pad && pos-pad<len {(b'0'+app.freq_input_digit(pos-pad)) as char}else{'-'};
        line.write_char(ch).ok();
    }
}


#[cfg(k6_designer)]
#[inline(never)]
fn designer_bitmap<D:DrawTarget<Color=BinaryColor>>(lcd:&mut D,data:&[u8],width:u32,p:Point){
    Image::new(&embedded_graphics::image::ImageRaw::<BinaryColor>::new(data,width),p).draw(lcd).ok();
}
#[cfg(k6_designer)]
#[inline(never)]
fn designer_small<D:DrawTarget<Color=BinaryColor>>(lcd:&mut D,text:&str,p:Point){
    Text::new(text,p,MonoTextStyle::new(&FONT_5X8,BinaryColor::On)).draw(lcd).ok();
}
