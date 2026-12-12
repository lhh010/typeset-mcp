// The title size adapts to the actual glyph widths, including Latin titles.
#let ts-cover(kind, header, label, title, subtitle, details, graphic) = {
  let formal = kind == "formal"
  let bold = kind == "bold"
  let serif = ("Noto Serif SC", "Source Han Serif SC", "SimSun", "Times New Roman", "Liberation Serif")
  let sans = ("Arial", "Microsoft YaHei", "Noto Sans CJK SC", "SimHei")
  let roman = ("Georgia", "Times New Roman", "Liberation Serif") + serif
  let ink = if bold { rgb("fff5da") } else if formal { rgb("232927") } else { rgb("132e44") }
  let muted = if bold { rgb("bcd1d9") } else { rgb("506271") }
  let accent = if bold { rgb("fcc554") } else { rgb("ad4022") }
  let rule(thick, color: ink) = line(length: 100%, stroke: thick + color)
  let title-block(maximum) = context {
    let heading(size) = text(font: serif, size: size, weight: 800, tracking: .045em, title)
    let w = measure(heading(maximum)).width
    let available = if formal { 440pt } else { 462pt }
    let size = calc.max(26pt, calc.min(maximum, maximum * (available / calc.max(w, 1pt))))
    set par(leading: size * .40)
    block(width: 100%, heading(size))
  }
  page(
    margin: if formal { (x: 27mm, y: 25mm) } else { 63pt },
    fill: if bold { rgb("102b3b") } else { white },
    header: none, footer: none, numbering: none, background: none,
  )[
    #set text(font: if formal { serif } else { sans }, fill: ink, size: 11pt)
    #set par(justify: false, spacing: 0pt, leading: .7em, first-line-indent: 0pt)
    #set block(spacing: 0pt)
    #if formal {
      set align(center)
      if header != [] {
        text(size: 14pt, weight: 600, tracking: .08em, header)
        v(16pt)
      }
      rule(1pt)
      v(3pt)
      rule(.35pt)
      v(1fr)
      text(size: 17pt, fill: accent, tracking: .055em, weight: 600, label)
      v(35pt)
      title-block(52pt)
      if subtitle != [] {
        v(30pt)
        text(font: roman, size: 14pt, fill: muted, subtitle)
      }
      v(1.12fr)
      if details.len() > 0 {
        align(center, block(width: 76%)[
          #set align(left)
          #for (key, value) in details {
            grid(columns: (90pt, 1fr), align: horizon,
              text(size: 11pt, fill: muted, key), text(font: roman, size: 13pt, value))
            v(12pt)
            rule(.55pt, color: rgb("cecac0"))
            v(16pt)
          }
        ])
      }
      v(.34fr)
    } else {
      grid(columns: (1fr, auto), column-gutter: 14pt, align: horizon,
        text(size: 12pt, weight: 700, header),
        text(size: 11pt, weight: 700, tracking: .08em, fill: accent, label))
      v(14pt)
      rule(.9pt, color: if bold { muted } else { ink })
      v(1fr)
      title-block(if bold { 108pt } else { 56pt })
      if subtitle != [] {
        v(31pt)
        text(font: roman, size: if bold { 22pt } else { 18pt },
             style: if bold { "italic" } else { "normal" },
             fill: if bold { accent } else { muted }, subtitle)
      }
      if graphic != [] {
        v(.9fr)
        align(center, graphic)
      }
      v(1.15fr)
      if details.len() > 0 {
        rule(.8pt, color: if bold { muted } else { ink })
        v(16pt)
        let count = if details.len() == 4 { 2 } else { calc.min(3, details.len()) }
        grid(columns: (1fr,) * count, column-gutter: 14pt, row-gutter: 16pt,
          ..details.map(pair => block(width: 100%)[
            #text(size: 9pt, fill: muted, pair.first())
            #v(9pt)
            #text(size: 11pt, font: roman, pair.last())
          ]))
      }
    }
  ]
}
