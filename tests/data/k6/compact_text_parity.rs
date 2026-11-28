mod compact_text;
#[cfg(test)]
mod tests {
    use super::compact_text;
    use embedded_graphics::{mock_display::MockDisplay,mono_font::{ascii::{FONT_4X6,FONT_5X8,FONT_6X10},MonoTextStyle},pixelcolor::BinaryColor,prelude::*,text::Text};
    #[test]
    fn font_pixel_parity() {
        for font in [&FONT_4X6,&FONT_5X8,&FONT_6X10,&profont::PROFONT_14_POINT] {
            for c in 32u8..127 {
                for p in [Point::new(0,0),Point::new(12,25),Point::new(60,63)] {
                    for ink in [BinaryColor::On,BinaryColor::Off] {
                        let mut a=MockDisplay::new();let mut b=MockDisplay::new();
                        a.set_allow_out_of_bounds_drawing(true);b.set_allow_out_of_bounds_drawing(true);
                        let bytes=[c];let text=std::str::from_utf8(&bytes).unwrap();
                        let style=MonoTextStyle::new(font,ink);
                        let pa=Text::new(text,p,style).draw(&mut a).unwrap();
                        let pb=compact_text::Text::new(text,p,style).draw(&mut b).unwrap();
                        assert_eq!(a,b,"glyph {c} at {p:?}");assert_eq!(pa,pb);
                    }
                }
            }
            for text in ["", "FLUX 443.500", "AB\nCD", "AB\r\nCD", "AB\n", "A\rB","µ?"] {
                let mut a=MockDisplay::new();let mut b=MockDisplay::new();
                a.set_allow_out_of_bounds_drawing(true);b.set_allow_out_of_bounds_drawing(true);
                let style=MonoTextStyle::new(font,BinaryColor::On);
                let p=Point::new(1,18);
                let pa=Text::new(text,p,style).draw(&mut a).unwrap();
                let pb=compact_text::Text::new(text,p,style).draw(&mut b).unwrap();
                assert_eq!(a,b,"{text:?}");assert_eq!(pa,pb,"{text:?}");
            }
        }
    }
}
