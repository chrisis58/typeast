// pnpm run sync:report ../../typeast-examples <full-commit-or-report-tag>
import { exampleSource } from './example-source.mjs'

const { link, excerpt, save } = exampleSource('report')
link('report-project', 'pyproject.toml')
link('report-notice', 'NOTICE.md')
link('report-guide', 'README.md')
link('report-guide-zh', 'README.zh-CN.md')
link('report-entry', 'manuscript/main.md')
link('report-may-data', 'manuscript/data/2025-05.yml')
excerpt('report-june-data', 'manuscript/data/2025-06.yml', 'yaml',
  /^  monthly:\n    real_hourly: \[.+\]$/m)
excerpt('report-defaults', 'manuscript/defaults.yml', 'yaml', /^profiles:\n[\s\S]*?(?=\ndocx:)/m)
link('report-issue', 'src/reportkit/issue.py')
link('report-chart', 'src/reportkit/chart.py')
link('report-native', 'src/reportkit/native.py')
for (const month of ['05', '06']) {
  for (const ext of ['docx', 'pdf']) {
    link(`report-${month}-${ext}`, `preview/Real-Earnings-2025-${month}.${ext}`, true)
  }
}
save([
  [1, 'chart', 'Monthly changes', '环比变化', true],
  [4, 'table', 'Table A-2', '统计表 A-2', true],
  [5, 'note', 'Two-column note', '双栏技术说明', true],
])
