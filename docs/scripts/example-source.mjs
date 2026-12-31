// Keep only small excerpts and links in this repository. Site builds work offline.
import { execFileSync } from 'node:child_process'
import { writeFileSync } from 'node:fs'

export function exampleSource(folder) {
  const [, , repo, ref] = process.argv
  const byCommit = /^[0-9a-f]{40}$/.test(ref ?? '')
  if (!repo || !ref || !(byCommit || new RegExp(`^${folder}-v[\\w.-]+$`).test(ref))) {
    throw new Error(`Usage: pnpm run sync:${folder} <examples-repo> <${folder}-vVERSION|full-commit>`)
  }
  const git = (...args) => execFileSync('git', ['-C', repo, ...args], { encoding: 'utf8' }).trimEnd()
  const sha = git('rev-parse', '--verify', `${byCommit ? ref : "refs/tags/" + ref}^{commit}`)
  const root = 'https://github.com/chrisis58/typeast-examples'
  const raw = `https://raw.githubusercontent.com/chrisis58/typeast-examples/${ref}/${folder}`
  const files = new Set(git('ls-tree', '-r', '--name-only', sha, folder).split('\n'))
  const parts = [`<!-- Generated from typeast-examples ${ref} (${sha}) by scripts/sync-${folder}.mjs -->`]
  const links = [`[${folder}-workspace]: ${root}/tree/${ref}/${folder}`]
  function region(key, body) {
    parts.push(`<!-- #region ${key} -->\n${body}\n<!-- #endregion ${key} -->`)
  }
  function link(key, file, download = false) {
    check(file)
    const url = download ? raw : `${root}/blob/${ref}/${folder}`
    links.push(`[${key}]: ${url}/${file}`)
  }
  function dedent(text) {
    const lines = text.split('\n')
    const indents = lines
      .filter((line) => line.trim())
      .map((line) => line.match(/^[ \t]*/)[0].length)
    const minIndent = indents.length ? Math.min(...indents) : 0
    return minIndent ? lines.map((line) => line.slice(minIndent)).join('\n') : text
  }
  function excerpt(key, file, lang, selection = /[\s\S]+/) {
    link(key, file)
    const source = git('show', `${sha}:${folder}/${file}`)
    const match = source.match(selection)?.[0]
    if (!match || match.includes('~~~') || match.includes('<!--')) {
      throw new Error(`Check the ${key} excerpt in ${file} at ${ref}`)
    }
    const snippet = dedent(match)
    region(key, `~~~${lang}\n${snippet}\n~~~`)
  }


  function check(file) {
    if (!files.has(`${folder}/${file}`)) throw new Error(`Missing ${file} at ${ref}`)
  }
  function save(pages) {
    for (const [, name] of pages) check(`preview/pages/${name}.png`)
    const project = git('show', `${sha}:${folder}/pyproject.toml`)
    const typeast = project.match(/"typeast==([\w.-]+)"/)?.[1]
    if (!typeast) throw new Error(`Missing Typeast version pin at ${ref}`)
    const label = byCommit ? `${folder} · ${sha.slice(0, 7)}` : ref
    region('versions', `[${label}][${folder}-workspace] · [Typeast ${typeast}][${folder}-project]`)
    region('preview', `<DocumentPreview base="${raw}/preview/pages" :pages='${JSON.stringify(pages)}' />`)
    const clone = byCommit
      ? `git clone ${root}.git\ngit -C typeast-examples checkout --detach ${sha}`
      : `git clone --branch ${ref} --depth 1 ${root}.git`
    region('clone', `${clone}\ncd typeast-examples/${folder}`)
    region('links', links.join('\n'))
    writeFileSync(new URL(`../.vitepress/${folder}.inc`, import.meta.url), parts.join('\n\n') + '\n')
  }
  return { excerpt, link, links, root, save }
}
