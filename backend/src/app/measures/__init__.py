"""The dashboards' measures (B-core B.4; ADR-0077, EP-32; S2522, BC12a): one shared package below the slices and above
`ops`, that a slice asks for figures by dimension. It reads the mirror (`app.mirror`) and calls the domain's functions
(`app.domain`) for every amount; it adds, subtracts and turns none by itself, and never imports a slice."""
