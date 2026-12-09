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

    #[test]
    fn about_rule_pixel_parity() {
        use embedded_graphics::primitives::{Line,PrimitiveStyle,Rectangle};
        use embedded_graphics::geometry::Size;
        // MockDisplay clips beyond 64px. Check both halves of the 128px
        // rule independently so the inclusive end pixel is also verified.
        for x in [0,-64] {
            let mut a=MockDisplay::new();let mut b=MockDisplay::new();
            a.set_allow_out_of_bounds_drawing(true);b.set_allow_out_of_bounds_drawing(true);
            Line::new(Point::new(x,13),Point::new(x+127,13))
                .into_styled(PrimitiveStyle::with_stroke(BinaryColor::On,1)).draw(&mut a).unwrap();
            b.fill_solid(&Rectangle::new(Point::new(x,13),Size::new(128,1)),BinaryColor::On).unwrap();
            assert_eq!(a,b);
        }
    }
}
