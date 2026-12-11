# Dichotom

**A dichotomous key editor for taxonomists.** Write the key, not the typography.

[中文说明](README.zh-CN.md)

A local web app that turns a morphological character matrix into a Zootaxa-formatted
dichotomous key you can paste straight into a manuscript — and, when the matrix stops
being flexible enough, lets you finish the job by editing the tree itself.

![Interface](docs/interface.png)

---

## The problem

Writing a key is not a linear process. You start with a matrix, and somewhere around
the thirtieth species you discover that two of them are nearly identical, that four
others share a sculpture type, and that one of them has a tibial band that runs all
the way to the apex. Each of those discoveries may have to be inserted *above* a split
you made last week.

Most tools assume the structure is whatever the algorithm produced. This one assumes
the structure is what *you* decided, and that the algorithm is only there to get you
started.

## Three design decisions

**1. The matrix is a starting point, not the artifact.**
It is good at early planning: fifteen species, eight characters, everything filled in.
It is bad at late-stage surgery. So once the draft key exists, the editing surface
becomes the tree, and the matrix becomes reference data.

**2. The tree is what you edit.**
Select taxa, put them in a group, split that group, move it to the front of its branch,
write the lead text later. Every operation is reversible.

**3. Never silently drop a taxon.**
If a group still has two or more taxa that no character can separate, the tool does
*not* pick one and hide the rest. It hangs the whole group at the end of the branch,
in red, labelled `⚠ 4 species not separated`. A key that looks finished but is missing
taxa is the most dangerous kind of wrong.

## What it does

| | |
|---|---|
| **Matrix → key** | Fill a character matrix; the key is derived. Multi-state characters are expanded into chained dichotomies automatically. |
| **Zootaxa typography** | Measured from a real Zootaxa article, not guessed: 9 pt Times New Roman, fixed 11 pt leading, hanging indent 28 pt, 9 pt dot leaders, bold-italic taxon names with roman authors, a hyphen (not an en dash) as the alternative-lead marker. |
| **Tree editing** | Select taxa → group them → they split off. Promote a branch to the front of its group. Edit either lead's text at any time. |
| **Placeholders** | If you cannot yet say how two groups differ, leave the text empty. It renders as `（待写）`, and the key still builds. |
| **Live preview** | Key preview, matrix and tree stay in sync; clicking or hovering any of them locates the corresponding node in the others. |
| **Checks** | Unknown states, columns that never discriminate, partially filled characters, redundant columns, extreme 1-vs-N splits. |
| **Undo / redo** | 80 steps, whole-document snapshots. |
| **Distribution** | Optional per-taxon distribution, rendered in parentheses at the end of that taxon's lead. |
| **Plain text data** | CSV + JSON. Diffable, greppable, no database. |

Exported key:

![Exported key](docs/key-preview.png)

## Install

Requires Python 3.9+.

```bash
pip install python-docx pillow
```

Then:

```bash
python3 run.py ui examples/dryinidae      # open the editor
python3 run.py check examples/dryinidae   # validate the matrix
python3 run.py build examples/dryinidae   # export .docx + .md
python3 run.py new  my-new-key      # scaffold a new project
```

On macOS you can double-click **start.command** / **new-project.command**;
on Windows, **start.bat** / **new-project.bat**. You can also drop a project
folder onto the launcher.

## A project is a folder

```
my-key/
├── project.json     typography and titles
├── taxa.csv         id, name, author, rank, distribution, show_dist
├── characters.csv   id, name, state code, state text   ← row order = priority
├── matrix.csv       states by taxon × character
├── splits.csv       manual groupings (the tree edits)
└── 输出/            generated .docx / .md
```

Cell values: a state code, `?` (unknown), `0/1` (polymorphic), or empty.

## How the tree is built

Two structural rules matter:

- **Character priority is scope, not column position.** A character's scope is the set
  of taxa you actually filled in. Inside a group, the narrowest applicable character is
  asked first. If you filled a character for six species, it will never be asked at a
  broader level — fill more species to widen it.
- **Manual groupings win.** Once you split a group by hand, that structure is respected;
  characters only fill in the branches where no manual split applies. Set
  `"structure": "character-first"` in `project.json` to reverse this.

Opposite leads within a couplet are ordered by subtree size, smallest first, so the
main line keeps moving down the page.

## Typography

The exporter writes real Word paragraphs with real tab stops and real character
spacing, so the file stays editable. If Times New Roman cannot be found on the system,
it falls back to a Word tab leader (slightly denser dots) instead of failing.

`project.json` exposes the measurements:

```json
{
  "body_size": 9, "line_spacing": 11, "indent": 28,
  "dot_pitch": 9, "leader": "spaced",
  "numbering": { "period": true, "alternative": "-" },
  "terminal": { "abbreviate_genus": false, "author": true },
  "ordering": "size", "structure": "manual-first"
}
```

## Roadmap

- Import a key from a PDF into the tree (in progress conceptually — see issue tracker)
- Species cards: notes, habitus and detail images attached to a taxon
- Canvas view for large trees

## Known limitations

- Single user, single machine; no collaboration.
- One state per taxon per character. Polymorphism is flagged, not modelled.
- The dichotomous form forces every multi-state character into nested binary splits;
  the intermediate lead text is yours to write.
- Word and LibreOffice render dot leaders slightly differently. Check the PDF proof.

## License

MIT. See [LICENSE](LICENSE).
