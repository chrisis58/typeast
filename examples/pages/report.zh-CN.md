---
build:
  read-only: false
layout: page-layout
params:
  layout:
    page-layout:
      header:
        text: "阅读记录"
profiles:
  review:
    build:
      pre-publish: [git-review]
    params:
      hook:
        git-review:
          deletions: comments
---

[概览](overview.zh-CN.md){.compose}

[记录](notes.zh-CN.md){.compose}
