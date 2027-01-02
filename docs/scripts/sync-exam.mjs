// pnpm run sync:exam ../../typeast-examples <full-commit-or-exam-tag>
import { exampleSource } from './example-source.mjs'

const { link, excerpt, save } = exampleSource('exam')
link('exam-project', 'pyproject.toml')
link('exam-notice', 'NOTICE.md')
link('exam-guide', 'README.md')
link('exam-guide-zh', 'README.zh-CN.md')
link('exam-entry', 'manuscript/main.md')
excerpt('exam-questions', 'manuscript/questions.md', 'md',
  /^::: \{#q20 \.question \.method\}\n.+\n:::$/m)
link('exam-answers', 'manuscript/answers.yml')
link('exam-defaults', 'manuscript/defaults.yml')
link('exam-plan', 'src/examkit/plan.py')
link('exam-write', 'src/examkit/questions.py')
link('exam-layout', 'src/examkit/booklet.py')
link('exam-tests', 'tests/test_exam.py')
for (const [edition, suffix] of [['standard', ''], ['large', '-Large'], ['key', '-Key']]) {
  for (const ext of ['docx', 'pdf']) {
    link(`exam-${edition}-${ext}`, `preview/KS2-Arithmetic-2024${suffix}.${ext}`, true)
  }
}
save([
  [10, 'grid', 'Standard grid', '标准版竖式方格', true],
  [15, 'large', 'Large-print fractions', '大字版分数题', true],
  [2, 'key', 'Teacher key', '教师答案', true],
])
