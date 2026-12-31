// pnpm run sync:tender ../../typeast-examples <full-commit-or-tender-tag>
import { exampleSource } from './example-source.mjs'

const { link, excerpt, save } = exampleSource('tender')
link('tender-project', 'pyproject.toml')
link('tender-license', 'LICENSE')
link('tender-brief', 'BRIEF.md')
excerpt('combined', 'manuscript/main.md', 'md', /^\[封面与目录\][\s\S]*$/m)
link('commercial', 'manuscript/commercial.md')
link('technical', 'manuscript/technical.md')
link('items', 'manuscript/commercial/items.csv')
link('requirements', 'manuscript/matrix/requirements.csv')
excerpt('answer', 'manuscript/technical/scope.md', 'md', /^\[.+?\]\{\.answer req=R01\}/m)
link('bid-data', 'src/tenderkit/data.py')
link('bid-review', 'src/tenderkit/review.py')
link('bid-format', 'src/tenderkit/formatting.py')
link('bid-styles', 'src/tenderkit/styles.py')
link('transfer', 'manuscript/technical/assets/transfer.svg')
link('recovery', 'manuscript/technical/assets/recovery.svg')
link('matrix', 'preview/pages/matrix.png', true)
for (const edition of ['Bid', 'Price', 'Technical']) {
  link(`${edition}-docx`, `preview/docx/Library-${edition}.docx`, true)
  link(`${edition}-pdf`, `preview/Library-${edition}.pdf`, true)
}
save([
  [1, 'cover', 'Cover', '封面', true],
  [2, 'contents', 'Contents', '两级目录'],
  [5, 'prices', 'Itemized prices', '分项报价', true],
  [10, 'transfer', 'Book transfer', '跨馆归还', true],
  [18, 'recovery', 'Recovery timeline', '故障恢复'],
  [19, 'schedule', 'Delivery schedule', '实施进度'],
])
