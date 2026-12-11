#v(3.2cm)
#align(center)[
  #text(size: 26pt, weight: 700)[@@TITLE@@]
@@SUBTITLE@@
]
#v(2.4cm)
// A grid, not a table: this block is layout rather than data. A table would
// pull in the document-wide three-line styling (tinted header, rules).
#align(center)[
  #text(size: 11pt)[
  #grid(
    columns: (auto, auto),
    column-gutter: 1.6em,
    row-gutter: 0.75em,
    align: (right, left),
@@ROWS@@
  )
  ]
]
#pagebreak()
