from pathlib import Path
import re
import pdfplumber
from pypdf import PdfReader

root = Path('movie-profitability-latex')
(root / 'images').mkdir(exist_ok=True)
source = Path('C:/Users/reaga/Downloads/Data Science Paper (1).pdf')
pdf = pdfplumber.open(source)
reader = PdfReader(source)
for page, name in [(1, 'profit-ratio-distribution'), (5, 'z-test-comparison'), (6, 'spearman-comparison')]:
    im = list(reader.pages[page].images)[0]
    im.image.convert('RGB').save(root / 'images' / (name + '.png'))

def esc(s):
    s = s.replace('\u2019', "'").replace('\u2018', "'").replace('\u2013', '--').replace('\u2014', '---')
    mapping = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$', '#': r'\#', '_': r'\_', '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}', '≥': r'$\geq$', '×': r'$\times$', '−': r'$-$', '≈': r'$\approx$'}
    return ''.join(mapping.get(c, c) for c in s)

def inline(s):
    match = re.fullmatch(r'([0-9.]+) x 10\^(-?[0-9]+)', s)
    if match:
        return r'\(' + match[1] + r'\times 10^{' + match[2] + r'}\)'
    if s.startswith('rho = '):
        return r'\(\rho = ' + s[6:] + r'\)'
    if s.startswith('https://'):
        return r'\url{' + s + '}'
    replacements = {
        'H_0': r'\(H_0\)', 'H_1': r'\(H_1\)',
        'rho_s': r'\(\rho_s\)', 'p_Fresh': r'\(p_{\mathrm{Fresh}}\)',
        'p_Rotten': r'\(p_{\mathrm{Rotten}}\)',
    }
    tokens = re.split(r'(H_0|H_1|rho_s|p_Fresh|p_Rotten)', s)
    s = ''.join(replacements.get(x, esc(x)) for x in tokens)
    s = s.replace('!=', r'$\neq$').replace('>=', r'$\geq$')
    s = re.sub(r'(?<![A-Za-z])a\s*=\s*(0\.0[25]+)', r'\\(\\alpha = \1\\)', s)
    return s

def table(rows, caption=None):
    n = len(rows[0])
    widths = {2: [0.46, 0.46], 3: [0.25, 0.335, 0.335], 4: [0.23, 0.23, 0.23, 0.23]}[n]
    spec = '|' + '|'.join(r'>{\raggedright\arraybackslash}p{' + str(w) + r'\linewidth}' for w in widths) + '|'
    body = []
    for row in rows:
        body.append(' & '.join(inline(c.replace('\n', ' ')) for c in row) + r' \\ \hline')
    out = '\n\\par\\medskip\n\\noindent\\begin{minipage}{\\linewidth}\n\\small\n\\setlength{\\tabcolsep}{4pt}\n\\renewcommand{\\arraystretch}{1.15}\n'
    out += r'\begin{tabular}{' + spec + '}\n\\hline\n' + '\n'.join(body) + '\n\\end{tabular}\n'
    if caption:
        out += r'\par\smallskip{\centering\small\bfseries ' + esc(caption) + r'\par}' + '\n'
    return out + '\\end{minipage}\n\\par\\medskip\n'

tables = [p.find_tables() for p in pdf.pages]
data = [[t.extract() for t in ts] for ts in tables]
# Reunite tables that were split by page boundaries in the PDF.
spearman = data[1][1]
spearman[-1] = [a + ' ' + b for a, b in zip(spearman[-1], data[2][0][0])]
spearman += data[2][0][1:]
audience = data[4][1]
audience[-1] = [a + ' ' + b for a, b in zip(audience[-1], data[5][0][0])]
audience += data[5][0][1:]
captions = {
    (1,0): 'Figure 1 - Two-Sided Z-Test Variables',
    (1,1): 'Figure 2 - Spearman Rank Correlation Variables',
    (4,0): 'Figure 3 - Two-Prop Z-Test Critic Results',
    (4,1): 'Figure 4 - Two-Prop Z-Test Audience Results',
    (5,1): 'Figure 6 - Spearman Rank Correlation Critic Results',
    (6,0): 'Figure 7 - Spearman Rank Correlation Audience Results',
}
skip_tables = {(2,0), (5,0)}
sections = {'The Question', 'What Is The Data?', 'Hypotheses', 'Results', 'Evaluation', 'Conclusion', 'Response to Feedback'}
subsections = {'Cleaning Steps', 'Variables', 'Definitions', 'More Information', 'Practical Significance', 'Power', 'Multiple Comparisons', 'Confounding', 'Sampling Bias, Dependence, and Data Quality'}
subsections.update({'Two Proportion Z-Test 1 (Critic)', 'Two Proportion Z-Test 2 (Audience)', 'Spearman Rank Correlation Test 1 (Critic)', 'Spearman Rank Correlation Test 2 (Audience)', 'Two Proportion Z-Test Critic Results', 'Two Proportion Z-Test Audience Results', 'Spearman Rank Correlation Critic Results', 'Spearman Rank Correlation Audience Results'})
image_names = {1: ('profit-ratio-distribution', None), 5: ('z-test-comparison', 'Figure 5 - Z-test Comparison'), 6: ('spearman-comparison', 'Figure 8 - Spearman Rank Correlation Comparison')}
out = [r'''% Editable transcription of Data Science Paper (1).pdf.
% Text, formulas and tables can be edited below. Charts are preserved images.
% Original wording and numerical results are retained; this is not a statistical revision.
\documentclass[11pt,letterpaper]{article}
\usepackage[margin=1in]{geometry}
\usepackage[T1]{fontenc}
\usepackage{mathptmx}
\usepackage{amsmath}
\usepackage{array}
\usepackage{graphicx}
\usepackage[hidelinks]{hyperref}
\setlength{\parindent}{0pt}
\setlength{\parskip}{7pt}
\setlength{\emergencystretch}{2em}
\renewcommand{\baselinestretch}{1.12}
\begin{document}
\begin{center}
{\LARGE Movie Profitability Analysis}
\end{center}
\bigskip
''']
for pi, page in enumerate(pdf.pages):
    events = []
    bounds = [t.bbox for t in tables[pi]]
    for ti, t in enumerate(tables[pi]):
        if (pi,ti) not in skip_tables:
            rows = spearman if (pi,ti)==(1,1) else audience if (pi,ti)==(4,1) else data[pi][ti]
            events.append((t.bbox[1], 'block', table(rows, captions.get((pi,ti)))))
    for im in page.images:
        bounds.append((im['x0'], im['top'], im['x1'], im['bottom']))
        name, caption = image_names[pi]
        width = '0.55' if pi==1 else '1.0'
        content = '\n\\begin{center}\n' + r'\includegraphics[width=' + width + r'\linewidth]{images/' + name + '.png}\n'
        if caption:
            content += r'\par\smallskip{\small\bfseries ' + caption + '}\n'
        content += '\\end{center}\n'
        events.append((im['top']-0.2, 'block', content))
    def outside(obj):
        cx=(obj['x0']+obj['x1'])/2
        cy=(obj['top']+obj['bottom'])/2
        return not any(a-1 <= cx <= c+1 and b-1 <= cy <= d+1 for a,b,c,d in bounds)
    words = page.filter(outside).extract_words(x_tolerance=2, y_tolerance=3)
    lines=[]
    for word in words:
        if not lines or abs(lines[-1][0]-word['top'])>3:
            lines.append([word['top'],word['bottom'],[word]])
        else:
            lines[-1][1]=max(lines[-1][1],word['bottom'])
            lines[-1][2].append(word)
    for top,bottom,ws in lines:
        text=' '.join(w['text'] for w in sorted(ws,key=lambda w:w['x0']))
        if text=='Movie Profitability Analysis' or re.match(r'Figure \d+\s*-',text):
            continue
        if text in sections:
            events.append((top,'block','\n\\section*{'+esc(text)+'}\n'))
        elif text in subsections:
            events.append((top,'block','\n\\subsection*{'+esc(text)+'}\n'))
        else:
            events.append((top,'line',(text,bottom)))
    events.sort(key=lambda x:x[0])
    paragraph=[]
    last_bottom=None
    def flush():
        if paragraph:
            joined=' '.join(paragraph)
            if joined.startswith('- '):
                out.append('\\begin{itemize}\n\\item '+inline(joined[2:])+'\n\\end{itemize}\n')
            else:
                out.append(inline(joined)+'\n\n')
            paragraph.clear()
    for top,kind,value in events:
        if kind=='block':
            flush();out.append(value);last_bottom=None
        else:
            text,bottom=value
            if (last_bottom is not None and top-last_bottom>16) or text.startswith(('- ', 'Broad:', 'Specific:', 'This answer', 'Profitable :', 'ProfitRatio :', 'Fresh (', 'p_Fresh', 'p_Rotten', '|', 'H_0', 'H_1')):
                flush()
            paragraph.append(text);last_bottom=bottom
    flush()
out.append('\\end{document}\n')
tex = ''.join(out)
tex = tex.replace('\\end{itemize}\n\\begin{itemize}\n', '')
tex = tex.replace(r'|\(p_{\mathrm{Fresh}}\) $-$ \(p_{\mathrm{Rotten}}\)| $\geq$ 0.10 and p < 0.025', r'\[|p_{\mathrm{Fresh}} - p_{\mathrm{Rotten}}| \geq 0.10 \quad\text{and}\quad p < 0.025\]')
tex = tex.replace(r'|\(\rho_s\)| $\geq$ 0.20 and p < 0.025', r'\[|\rho_s| \geq 0.20 \quad\text{and}\quad p < 0.025\]')
(root/'main.tex').write_text(tex,encoding='utf-8')
(root/'README.txt').write_text('Movie Profitability Analysis - editable LaTeX\n\nEdit main.tex in Codex or upload this folder to Overleaf.\nCompile main.tex with pdfLaTeX. Keep the images folder beside main.tex.\nAll text and tables are editable. The three charts are extracted images;\nreplace those PNG files to change the plotted data.\nThe original wording and numerical results were retained without a statistical review.\nPagination has been reflowed, split tables reunited, and the final blank page omitted.\n',encoding='utf-8')
print('Created main.tex and three chart images.')
