---
build:
  read-only: false
layout: page-layout
params:
  layout:
    page-layout:
      header:
        text: "Reading log"
profiles:
  review:
    build:
      pre-publish: [git-review]
    params:
      hook:
        git-review:
          deletions: comments
---

[Overview](overview.md){.compose}

[Notes](notes.md){.compose}
