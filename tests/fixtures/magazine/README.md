# Synthetic magazine vocabulary

These fixtures contain no live program data. All programs, people, work items,
pages and URLs are synthetic.

- `acme` is the passing vocabulary fixture for `acme_wins`.
- `program_b` is a deliberately different configuration skeleton for AC-17.
- `person_a` and `person_b` are registry entity IDs.
- `https://acme.invalid` and `https://program-b.invalid` are non-routable URLs.
- Item IDs use `itm-...`; fact, section, group and audience IDs use lowercase
  words separated by hyphens.
- The `acme` item, edition and plan examples match the approved v7 shapes for
  section 6.3a, item section 6.3 and plan section 6.3.3.

The fixtures use placeholders such as `{{person:person_a}}` instead of copying
resolved names into authored text. Number-bearing reader-visible text is stored
as a sourced fact or in the explicitly permitted status metadata.

The `acme` vocabulary is also the parity-oriented fixture: section order,
primitive compatibility, labels, group fields, palette and the plan stay
configuration-driven so the same kernel can reproduce a private approved-page
projection. It uses normal item, owner-attestation and release identities rather
than a separate governance model. Feedback can therefore produce a configuration
edit, a renderer re-baseline or a correction release without creating another
content store.
