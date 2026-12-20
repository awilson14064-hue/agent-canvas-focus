from pathlib import Path
import resvg_py,cairo
def svg(w,h,title,body,vb=None):
 return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {vb or str(w)+" "+str(h)}" role="img" aria-label="{title}">\n{body}\n</svg>\n'
def write(name,content):
 Path(name+'.svg').write_text(content)
 Path(name+'.png').write_bytes(resvg_py.svg_to_bytes(svg_string=content,skip_system_fonts=True))
mark='''<rect x="4" y="4" width="120" height="120" rx="27" fill="#202020"/>
<g fill="none" stroke="#d8d8d8" stroke-width="5.5">
  <path d="M64 64H76 M88 40H81Q76 40 76 45V83Q76 88 81 88H88" stroke="#aaaaaa" stroke-width="4.5"/>
  <rect x="16" y="24" width="48" height="80" rx="9"/>
  <rect x="88" y="24" width="24" height="32" rx="6"/>
  <rect x="88" y="72" width="24" height="32" rx="6"/>
  <g stroke="#fafafa" stroke-linecap="round" stroke-linejoin="round">
    <path d="M34 52L47 64 34 76"/>
    <path d="M97 34L103.5 40 97 46 M97 82L103.5 88 97 94" stroke-width="3.75"/>
  </g>
</g>'''
write("cli_K-master",svg(1024,1024,'Three linked terminal windows with a prompt in each',mark,'128 128'))
ctx=cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32,1,1))
options=cairo.FontOptions()
options.set_hint_metrics(cairo.HINT_METRICS_OFF)
options.set_hint_style(cairo.HINT_STYLE_NONE)
ctx.set_font_options(options)
def at(x,y,scale,body):
 return f'<g transform="translate({x:.3f} {y:.3f}) scale({scale:.6f})">{body}</g>'
def outline(font,label,weight=True):
 ctx.select_font_face(font,cairo.FONT_SLANT_NORMAL,int(weight))
 ctx.set_font_size(100)
 ctx.new_path()
 ctx.move_to(0,0);ctx.text_path(label)
 x,y,r,b=ctx.path_extents()
 chunks=[]
 for t,p in ctx.copy_path():
  chunks.append('MLCZ'[int(t)]+' '.join(f'{i-(x if j%2==0 else y):.2f}'.rstrip('0').rstrip('.') for j,i in enumerate(p)))
 return r-x,b-y,'<path d="' + ''.join(chunks)+'"/>'
def txt(t,x,y,size,color='#bcbcbc',bold=False):
 w,h,d=outline('DejaVu Sans',t,bold)
 return at(x,y,size/75,f'<g fill="{color}">{d}</g>')
def word(font):
 if font=='Drawn':
  return 228,77,'''<g stroke="currentColor" fill="none" stroke-width="10" stroke-linejoin="round" stroke-linecap="round">
 <path d="M37 29C24 17 5 26 5 43S24 68 37 56 M55 5V50Q55 62 67 62H74 M91 25H102V62 M89 62H115 M134 72H166 M187 6V62 M221 6L187 40 M202 25L223 62"/>
 <circle fill="currentColor" stroke="none" cx="102" cy="6" r="6"/></g>'''
 return outline(font,'cli_K')
def lock(font,ink):
 w,h,d=word(font)
 scale=76/h
 return 152+w*scale,mark+at(152,26,scale,f'<g color="{ink}" fill="{ink}">{d}</g>')
fonts=['Ubuntu Mono','URW Gothic','DejaVu Sans Mono','Drawn']
labels=['Ubuntu Mono Bold','URW Gothic Demi','DejaVu Sans Mono Bold','Custom rounded']
s=['<rect width="1280" height="880" fill="#121212"/>','<rect y="184" width="640" height="696" fill="#efefef"/>',
 at(53,35,.57,'<g color="#f5f5f5">'+word('Drawn')[2]+'</g>'),txt('TYPE STUDY    /    B2',53,106,15),
 txt('48',900,119,13),txt('32',982,119,13),txt('24',1053,119,13),txt('16',1120,119,13)]
for x,n in [(908,48),(990,32),(1061,24),(1128,16)]:s.append(at(x-n/2,76-n/2,n/128,mark))
for i,font in enumerate(fonts):
 y=184+174*i
 if i:s.append(f'<path d="M48 {y}H592 M688 {y}H1232" stroke="#808080" opacity=".26"/>')
 for j,ink in enumerate(['#202020','#f8f8f8']):
  w,d=lock(font,ink)
  tag='ABCD'[i]
  write('cli_K-'+tag+('-dark' if j else '-light'),svg(round(w*4),512,'cli_K — '+labels[i],d,f'{w:.3f} 128'))
  s.append(at(52+j*640,y+47,.86,d))
 s.append(txt(tag+'    /    '+labels[i],56,y+22,15,'#555555',True))
write('cli_K-type',svg(1280,880,'cli_K terminal mark and four lettering options on light and dark surfaces','\n'.join(s)))
