// Schematic only. No document metadata is embedded in this drawing.
#let navy = rgb("132e44")
#let amber = rgb("e5a423")
#let ash = rgb("506271")
#let sans = ("Arial", "Microsoft YaHei", "Noto Sans CJK SC")
#align(center, block(width: 466pt, height: 248pt)[
  #let at(x, y, body) = place(top+left, dx: x*1pt, dy: y*1pt, body)
  #let edge = rgb("adbec5")
  #for i in range(24) {
    for j in range(13) {
      at(i*20, j*20, circle(radius: .62pt, fill: rgb("ced9de")))
    }
  }
  #for x in (0, 460) {
    for y in (0, 240) {
      at(x - 4, y, line(length: 8pt, stroke: .65pt + edge))
      at(x, y - 4, line(end: (0pt, 8pt), stroke: .65pt + edge))
    }
  }
  #let p(x,y) = (x*1pt, y*1pt)
  #let path(pen) = curve(stroke: pen,
    curve.move(p(139, 194)),
    curve.cubic(p(23, 194), p(11, 93), p(110, 71)),
    curve.cubic(p(165, 59), p(204, 78), p(274, 48)),
    curve.cubic(p(389, -1), p(470, 114), p(362, 166)),
    curve.cubic(p(299, 197), p(227, 194), p(139, 194)),
    curve.close())
  #at(0,0,path(30pt + rgb("e6edf0")))
  #at(0,0,path(29pt + rgb("f4f7f8")))
  #at(0,0,path(4pt + amber))
  #at(0,0,polygon(p(138,194), p(209,159), p(209,229),
    fill: rgb("188e9623"), stroke: (paint:rgb("388d96"), thickness:.65pt, dash:"dashed")))
  #at(0,0,curve(stroke: .65pt + ash,curve.move(p(138,183)),curve.line(p(138,128)),curve.line(p(110,128))))
  #at(138,194,box[
    #place(top+left, dx: -18pt, dy: -12pt, rect(width:36pt,height:24pt,fill:navy,radius:5pt))
    #for y in (-15,10) { at(-10,y,rect(width:17pt,height:5pt,fill:navy,radius:1.4pt)) }
    #at(-9,-7,circle(radius:7pt,fill:rgb("658596"),stroke:1pt+white))
    #at(-5,-3,circle(radius:3pt,fill:white))
    #at(11,-6,rect(width:5pt,height:12pt,fill:rgb("56b7ba"),radius:1pt))
  ])
  #at(107,114,text(size:9pt,font:sans,fill:navy)[巡线小车])
  #at(0,0,curve(stroke:.65pt+rgb("277e85"),curve.move(p(209,164)),curve.line(p(229,140)),curve.line(p(244,140))))
  #at(250,136,text(size:9pt,font:sans,fill:rgb("20767c"))[相机视野])
  #at(0,0,curve(stroke:.65pt+ash,curve.move(p(323,38)),curve.line(p(349,10)),curve.line(p(364,10))))
  #at(370,6,text(size:9pt,font:sans,fill:navy)[闭合黄线])
  #at(0,0,polygon(p(291,183),p(299,185),p(293,190),fill:navy))
])
