// pnpm run sync:manual ../../typeast-examples <full-commit-or-manual-tag>
import { exampleSource } from './example-source.mjs'

const { link, excerpt, save } = exampleSource('manual')
link('manual-project', 'pyproject.toml')
link('manual-notice', 'NOTICE.md')
link('manual-findings', 'FINDINGS.md')
link('manual-findings-zh', 'FINDINGS.zh-CN.md')
excerpt('manual-caption', 'manuscript/main.md', 'md',
  /^!\[Figure 13\]\(assets\/fig13-screen-map\.png\)\n\n\*\*Figure 13 .+\*\*$/m)
link('manual-defaults', 'manuscript/defaults.yml')
link('manual-structure', 'src/manualkit/structure.py')
link('manual-native', 'src/manualkit/native.py')
link('manual-docx', 'preview/PackBox-Studio-User-Manual.docx', true)
link('manual-pdf', 'preview/PackBox-Studio-User-Manual.pdf', true)
link('manual-print', 'preview/PackBox-Studio-Print.pdf', true)
save([
  [2, 'dieline', 'Dieline and labels', '刀模图与标注', true],
  [8, 'screen', 'Window map', '界面说明', true],
  [25, 'reference', 'Keyboard and mouse', '键盘与鼠标速查', true],
])
