from pathlib import Path
from subprocess import run
def svg(w,h,view,title,contents):
 return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{view}" role="img" aria-label="{title}">
{contents}
</svg>
'''
def mark(weight,soft):
 link='M88 40H81Q76 40 76 45V83Q76 88 81 88H88' if soft else 'M88 40H76V88H88'
 return f'''<rect x="4" y="4" width="120" height="120" rx="27" fill="#101e31"/>
<g fill="none" stroke="#78e6f4" stroke-width="{weight}">
  <path d="M64 64H76 {link}" stroke-width="{weight-1}"/>
  <rect x="16" y="24" width="48" height="80" rx="9"/>
  <rect x="88" y="24" width="24" height="32" rx="6"/>
  <rect x="88" y="72" width="24" height="32" rx="6" stroke="#b99afa"/>
  <g stroke="#effbff" stroke-linecap="round" stroke-linejoin="round">
    <path d="M27 55l9 9-9 9 M44 73h9"/>
    <path d="M96 45h8 M96 93h8" stroke-width="{weight-1}"/>
  </g>
</g>'''
def draw(name,s):
 Path(name+'.svg').write_text(s)
 run(['ffmpeg','-loglevel','error','-y','-i',name+'.svg','-frames:v','1',name+'.png'],check=True)
def txt(x,y,s,size=16,c='#b9c8d9',bold=400,align='middle'):
 return f'<text x="{x}" y="{y}" fill="{c}" font-family="DejaVu Sans" font-size="{size}" font-weight="{bold}" text-anchor="{align}">{s}</text>'
def show(cx,y,z,s):
 return f'<g transform="translate({cx-z/2} {y}) scale({z/128})">{s}</g>'
s=['<rect width="1200" height="880" fill="#080f1b"/>',
txt(52,61,'cli_K',33,'#78e6f4',700,'start'),txt(160,60,'Terminal icon',28,'#effbff',500,'start'),
txt(1142,57,'16   /   32   /   48 px',16,'#b9c8d9',400,'end'),
'<path stroke="#24354c" d="M52 94H1148 M52 500H1148"/>',
txt(54,159,'01',19,'#78e6f4',700,'start'),txt(54,189,'Square',19,'#effbff',500,'start'),txt(54,213,'turns',19,'#effbff',500,'start'),
txt(54,558,'02',19,'#b99afa',700,'start'),txt(54,588,'Soft',19,'#effbff',500,'start'),txt(54,612,'turns',19,'#effbff',500,'start')]
for row in range(2):
 for i,(width,name) in enumerate(zip([4,5.5,7],['Fine','Medium','Bold'])):
  key='ABC'[i]+str(row+1)
  cx=319+324*i
  top=130+row*390
  m=mark(width,row)
  draw(key,svg(1024,1024,'0 0 128 128','Terminal connected to two stacked windows with cursors',m))
  s+=[show(cx,top,216,m),txt(cx,top+247,key+'   '+name,19,'#effbff',600)]
  for x,size in [(-60,16),(-8,32),(58,48)]:s.append(show(cx+x,top+298-size/2,size,m))
draw('review',svg(1200,880,'0 0 1200 880','Terminal icon weight and corner comparison','\n'.join(s)))
