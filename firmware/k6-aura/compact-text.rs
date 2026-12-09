//! Small transparent monochrome text renderer, retaining existing font bitmaps.
//! Only installed at call sites using MonoTextStyle::new (no decorations or background).
//! SPDX-License-Identifier: GPL-3.0-only
use embedded_graphics::{image::GetPixel, mono_font::MonoTextStyle, pixelcolor::BinaryColor, prelude::*};
pub struct Text<'a> {
    text: &'a str,
    pos: Point,
    font: &'a embedded_graphics::mono_font::MonoFont<'a>,
    ink: Option<BinaryColor>,
}
impl<'a> Text<'a> {
    pub fn new(text: &'a str, pos: Point, style: MonoTextStyle<'a, BinaryColor>) -> Self {
        Self {text,pos,font:style.font,ink:style.text_color}
    }
    #[inline(never)]
    pub fn draw<D: DrawTarget<Color=BinaryColor>>(&self, lcd: &mut D) -> Result<Point,D::Error> {
        let f=self.font;
        let Some(ink)=self.ink else {return Ok(self.pos);};
        let w=f.character_size.width;
        let h=f.character_size.height;
        if w==0 || f.image.size().width<w {return Ok(self.pos);}
        let cols=f.image.size().width/w;
        let advance=(w+f.character_spacing) as i32;
        let mut p=self.pos;
        let mut chars=self.text.chars().peekable();
        while let Some(c)=chars.next() {
            if c=='\n' {p.x=self.pos.x;p.y+=h as i32;continue;}
            if c=='\r' && matches!(chars.peek(),None|Some('\n')) {continue;}
            let idx=f.glyph_mapping.index(c) as u32;
            let gx=(idx%cols*w) as i32;
            let gy=(idx/cols*h) as i32;
            let top=p.y-f.baseline as i32;
            for y in 0..h as i32 {
                for x in 0..w as i32 {
                    if f.image.pixel(Point::new(gx+x,gy+y))==Some(BinaryColor::On) {
                        lcd.draw_iter(core::iter::once(Pixel(Point::new(p.x+x,top+y),ink)))?;
                    }
                }
            }
            p.x+=advance;
        }
        if p.x!=self.pos.x {p.x-=f.character_spacing as i32;}
        Ok(p)
    }
}
