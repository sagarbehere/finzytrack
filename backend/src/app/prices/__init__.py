"""Prices from outside (ARCHITECTURE.md §2.2; I-investments B.5; S3008): the sources and their look-ups.

`core` builds each source's requests and reads its answers, pure; `lookups` sends one over the `Http` port. Nothing
here asks for the user's consent, writes a price or is offered to anyone yet: the consent and the operations are
I-investments P6's, which joins this package to the slices' line."""
