# Taste rules (template)

`mx-architect` adds this section to the project's `DESIGN.md` through a decision record, on the
owner's approval, the first time a design-grill session proposes ledger lines. A design-grill
session never creates it, and it never goes into `AGENTS.md`. Its first lines index rulings the
owner has already made, each naming its source; it adds no rule of its own.

```markdown
## Taste rules

The ledger of the `design-grill` skill. It is an index of rules already ruled and adds none: each
line restates in short the ruling or section it names, which alone holds the rule, its exceptions
and any amendment. Where a line and its source differ, the source wins. A line is added only by
the decision record that rules it, in the same pull request. The design-grill skill checks each
screen against this list, and a brief for UI work may cite it. Nothing else enforces it.

1. <rule, in one line, with its exceptions> (<ruling id or section>).
2. ...
```

Good lines are specific and checkable on a screen ("tiles carry no tint; colour sits only on the
change"). Lines that cannot be checked ("make it feel premium") do not belong.
