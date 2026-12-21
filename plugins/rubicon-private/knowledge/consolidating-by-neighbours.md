# Consolidating labels by their causes and effects

This page is for anyone consolidating a long list of factor labels from a causal map, a researcher, an evaluator or an AI agent, who finds that the wording of the labels does not settle which ones belong together. It adds one kind of evidence to the rules on [consolidating overlapping labels](https://garden.causalmap.app/consolidating-labels/): what each label leads to, and what leads to it.

## The idea

Labels worded alike can do different work, and labels worded differently can do the same work. In a causal map the work can be seen. Each label has effects (the factors it leads to) and causes (the factors that lead to it), which together are its neighbours in the map. Labels with the same neighbours are probably one factor, said in different ways. Labels that share a word but have different neighbours are probably two factors.

A small invented example, for the labels containing "training". Each row is one label, and the other two columns name the factors it is linked to.

| Label | Leads to | Led to by |
|---|---|---|
| `Attended the training` | `Tried the new method` | `Invitation from the NGO` |
| `Went on the course` | `Tried the new method` | `Invitation from the NGO` |
| `Training was too short` | `Asked for a follow-up visit` | `Programme budget was cut` |

The first two are worded differently but have the same causes and effects, so they are candidates for one factor. The third shares a word with the first and has different causes and effects, so it is another factor.

## Cautions

- **Shared neighbours count as evidence without being proof.** Rainfall and seed variety both lead to higher yields but are plainly two factors. Use causes and effects to choose among labels that already look like candidates (they are about the same topic, or contain the same word). Searching the whole map for candidates this way would throw up too many false ones.
- **Look at both sides.** Labels that share causes and effects are a stronger case than labels that share only one of the two.
- **Count the links behind each label.** A label with one or two links has too little to compare. Leave it to the wording, or leave it alone, as the page on [consolidating labels](https://garden.causalmap.app/consolidating-labels/) advises.
- **The neighbours may need consolidating too.** If one label leads to `Tried the new method` and another to `Started using the new method`, their effects look different until those two are merged. Start with the most used labels, then look again.
- **Opposite poles often share their neighbours.** `Employment` and `Unemployment` share many causes and many effects, yet they stay apart (see [combining opposites](https://garden.causalmap.app/combining-opposites/)).

## By hand in the Causal Map app

The Links table suits this job, because each row is one link with its cause and effect side by side.

- Narrow the links first with an analysis filter if you want to, for example to one group of sources, or leave the whole project in view.
- Type the word you are consolidating, say "training", into the search box of the Links table. The table shows the links with that word in the cause or the effect.
- Sort by Cause. Rows with the same cause are then next to each other, and the Effect column shows what that label leads to. Then sort by Effect: the Cause column shows what leads to each label.
- Where the rows are not enough to decide, read the Quote column.
- Tick the rows you want to change, type the new label into the Replace box, check the preview and press Replace.

Replace changes only the rows you tick. A label you want to merge has to be ticked everywhere it appears, as a cause and as an effect, or its other links keep the old wording and the label is split in two. Replace also overwrites the stored labels; to try a grouping without committing to it, see [recoding labels temporarily](https://garden.causalmap.app/howto-recode-temp/).

Search/replace in the Links table is described on the [Links panel](https://garden.causalmap.app/links-panel/) page, and the same tools in the Factors table on [bulk relabelling factors](https://garden.causalmap.app/howto-bulk-relabel/).

## MapCat can do some of this

Filter to the labels you are interested in, then ask MapCat to suggest a revised codebook with a small number of labels. With the pre-clustering switch off (its default), the model is shown each label together with the factors it most often leads to and is led to by, and it is told to give those more weight than the wording, as in [consolidating overlapping labels](https://garden.causalmap.app/consolidating-labels/). So it does part of what you did by hand.

It is a model's judgement and not a measure of shared causes and effects. The app does not have a setting that makes it favour shared neighbours more strongly. It is shown only the few most frequent neighbours of each label, and where there are many more links than labels asked for it reads a random sample of the links. With pre-clustering on, the labels are first grouped by the similarity of their wording alone, with causes and effects left out. Treat its groups as proposals, and check them against the cautions above.

Where a codebook fixes the first level of each label and the second level is free, MapCat's grouping of the second level always uses causes and effects in this way; see [grouping the second level](https://garden.causalmap.app/second-level-clusters/).

## See also

- [Consolidating overlapping labels into a shorter list](https://garden.causalmap.app/consolidating-labels/) for the rules on groups, names and opposites.
- [Grouping the second level](https://garden.causalmap.app/second-level-clusters/) when only the first level has a codebook.
- [Bulk relabelling factors](https://garden.causalmap.app/howto-bulk-relabel/) for search/replace and Bulk Edit.
- [Different kinds of coding and recoding](https://garden.causalmap.app/kinds/) for the recoding modes.

---

*I sometimes use AI to help draft these pages, but the final text is ours.*

<!-- Generated by the Causal Map Garden build from the garden page "904 Consolidating labels by their causes and effects ((consolidating-by-neighbours))" (https://garden.causalmap.app/consolidating-by-neighbours/). Edit that page; the next Garden build publishes it. -->
