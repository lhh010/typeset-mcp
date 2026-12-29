// These pages are outside the original pagination and never index themselves.
#let ts-page-index(title, sheet, total, wide, summaries, rows) = page(
  paper: if wide { "presentation-16-9" } else { "a4" },
  margin: if wide { (x: 62pt, y: 32pt) } else { (x: 62pt, y: 52pt) },
  columns: 1, header: none, footer: none, numbering: none,
  background: none, foreground: none, fill: white,
)[
  #let ink = rgb("#193448")
  #let accent = rgb("#116774")
  #let muted = rgb("#435c6b")
  #set text(font: ("Arial", "Noto Sans CJK SC", "Microsoft YaHei", "PingFang SC",
    "Liberation Sans", "DejaVu Sans"), size: 10pt, fill: ink, weight: 400)
  #set par(leading: 4pt, spacing: 0pt, justify: false, first-line-indent: 0pt)
  #set block(above: 0pt, below: 0pt)
  #show link: set text(fill: ink)
  #show heading: it => text(size: if wide { 18pt } else { 24pt }, weight: 700, fill: ink, it.body)
  #let folio(n) = if n < 10 { "0" + str(n) } else { str(n) }
  // Bound unbreakable identifiers as well as ordinary prose. Use real glyph
  // advances so a wide token cannot overlap the arrow or the next entry.
  #let fit(value, lines) = layout(area => {
    let chars = value.clusters()
    for n in range(lines) {
      let last = n == lines - 1
      let available = area.width - 1pt
      if measure(text(chars.join())).width <= available {
        text(chars.join())
        break
      }
      let suffix = if last { "…" } else { "" }
      let lo = 0
      let hi = chars.len()
      while hi - lo > 1 {
        let mid = calc.floor((lo + hi) / 2)
        if measure(text(chars.slice(0, mid).join() + suffix)).width <= available {
          lo = mid
        } else { hi = mid }
      }
      if chars.at(lo).contains(regex("[a-zA-Z0-9]")) {
        for i in range(calc.max(0, lo - 14), lo).rev() {
          if chars.at(i) == " " { lo = i; break }
        }
      }
      text(chars.slice(0, lo).join() + suffix)
      if not last {
        linebreak()
        chars = chars.slice(lo).join().trim().clusters()
      }
    }
  })
  #grid(columns: (1fr, auto), align: horizon,
    heading(level: 1, outlined: false, bookmarked: sheet == 1, numbering: none, title),
    text(size: 11pt, fill: accent, weight: 600)[#folio(rows.first().at(0)) – #folio(rows.last().at(0))],
  )
  #v(if wide { 8pt } else { 16pt })
  #line(length: 100%, stroke: 1.2pt + accent)
  #let row-height = if wide { if summaries { 81pt } else { 40pt } } else {
    if summaries { 71pt } else { 35.5pt }
  }
  #for (n, topic, excerpt) in rows {
    link((page: n, x: 0pt, y: 0pt), block(
      width: 100%, height: row-height, breakable: false,
      stroke: (bottom: .5pt + rgb("#cfdee2")),
      inset: (x: 3pt),
    )[
      #align(horizon)[
        #grid(columns: (45pt, 1fr, 16pt), align: horizon,
          text(size: if summaries { 16pt } else { 12pt }, weight: 700, fill: accent, folio(n)),
          [
            #text(size: if wide { 16pt } else { 11pt }, weight: 700, fill: ink, fit(topic, 1))
            #if summaries and excerpt != "" {
              v(7pt)
              text(size: if wide { 13pt } else { 9.5pt }, fill: muted, fit(excerpt, 2))
            }
          ],
          text(size: 13pt, fill: accent)[↗],
        )
      ]
    ])
  }
  #v(1fr)
  #text(size: 9pt, fill: muted)[#title #h(1fr) #sheet / #total]
]
