// The same vector study fits a wide report plate and a tall slide panel.
#let ts-plate = block(width: 100%, height: 100%, clip: true, fill: ts-accent.darken(38%))[
  #layout(size => {
    let w = size.width
    let h = size.height
    let point(x, y) = (x * w, y * h)
    for i in range(62) {
      let t = i / 61
      let ink = ts-accent.lighten((18 + t * 75) * 1%)
      place(top + left, curve(
        fill: none, stroke: (if calc.rem(i, 10) == 0 { 1pt } else { 0.45pt }) + ink,
        curve.move(point(-0.02, 1.06 - 0.72 * t)),
        curve.cubic(point(0.36, 0.94 - 1.75 * t), point(0.54, -0.6 + 2.4 * t), point(1.02, 0.68 - 0.66 * t)),
      ))
    }
  })
]
#let ts-cover(title, subtitle, author, date, label, slide: false) = page(
  numbering: none, footer: none, header: none,
  background: if slide { place(right + top, block(width: 36%, height: 100%, ts-plate)) },
)[
  #set par(justify: false, leading: 0.58em)
  #let width = if slide { 61% } else { 100% }
  #block(width: width)[
    #box(width: 24pt, height: 3pt, baseline: 2pt, fill: ts-accent)
    #h(5pt)
    #text(size: 10pt, weight: 700, tracking: 0.09em, fill: ts-accent, label)
  ]
  #v(1fr)
  #block(width: width)[
    #text(size: if slide { 36pt } else { 32pt }, weight: 700, fill: ts-ink, title)
    #if subtitle != [] {
      v(0.85em)
      text(size: if slide { 17pt } else { 14pt }, fill: ts-muted, subtitle)
    }
  ]
  #v(1fr)
  #if not slide {
    block(width: 100%, height: 33%, ts-plate)
    v(1.8em)
  }
  #block(width: width)[
    #set text(size: if slide { 12pt } else { 11pt })
    #grid(columns: (1fr, auto), column-gutter: 1em, author, text(fill: ts-muted, date))
  ]
]
