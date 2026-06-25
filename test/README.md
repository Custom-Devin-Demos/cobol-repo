# CBSA Characterization-Test Safety Net

This tree mirrors `src/base/cobol_src/`. Each `<PROGRAM>/` directory holds the
characterization-test driver and input fixtures for one base COBOL program; recorded
outputs ("golden masters") live under `golden/<PROGRAM>/`. The shared replay/diff harness
and CI hook live under `harness/`.

Read `doc/SAFETY_NET_CONVENTIONS.md` before adding anything here — it defines the mandatory
format for design docs, fixtures, and golden masters. The program inventory and coverage
matrix are in `doc/CBSA_Program_Inventory.md`.
