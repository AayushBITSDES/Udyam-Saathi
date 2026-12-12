# PIN data provenance

This note records where the bundled PIN artifact came from, what was changed when it was
built, and how to verify or rebuild it offline. It is deliberately precise about what the
repository does **not** record: nothing here claims the data is official, current, or complete.

## Current committed artifact

| Item | Value |
|---|---|
| Artifact | `app/data/pincodes.json.gz` (gzip-compressed JSON, `mtime=0`) |
| Compressed size | 856,718 bytes |
| Compressed SHA-256 | `412c03e449b0cab354fdfa2a1a924c86519f3bcca2e36cbdd605ba8e38c65f70` |
| Decompressed JSON size | 2,222,009 bytes |
| Decompressed JSON SHA-256 | `a2405179e9aa4d8dafc39d623c718869f9036f91d9bcfbf32adcbaccce43aad8` |
| Embedded `source` | `GeoNames postal codes for India (CC BY 4.0), https://www.geonames.org` |
| Builder | `scripts/build_pincodes.py` |

Inventory of the JSON inside the artifact (verified by
`tests/test_pincodes_provenance.py`):

| Content | Count |
|---|---|
| PIN keys | 19,238 (all match `[1-9]\d{5}`) |
| Place-name entries across all PINs | 155,537 |
| `states` table | 36 entries, all 36 referenced by a PIN |
| `districts` table | 658 entries, 630 referenced by a PIN |
| `subs` table (sub-districts) | 10,036 entries, 5,349 referenced by a PIN |
| PINs whose sub-district is `NA` | 1,002 (no PIN has `NA`/empty state or district) |

Spot check: PIN `421301` resolves to Maharashtra / Thane / Kalyan.

At runtime `app/lookup.py` loads this file and nothing else — there is no network lookup
and no live refresh. `find_pin` searches it, a confirmed PIN fills state and district from
it, and the portal's district lists are derived from it (see SPEC.md).

## Source, attribution and licence

- Upstream download named by the builder: <https://download.geonames.org/export/zip/IN.zip>
  (GeoNames), whose extracted `IN.txt` the builder reads. The builder itself downloads
  nothing.
- Licence as recorded in the artifact and builder: **GeoNames, CC BY 4.0**
  (<https://creativecommons.org/licenses/by/4.0/>). Attribution to GeoNames is kept in the
  artifact's embedded `source` string; this note and the builder docstring are the record
  of changes made (next section). The dataset licence is separate from this repository's
  own code licence.

## Adaptations made by the builder

`scripts/build_pincodes.py` transforms the GeoNames file as follows (this is the complete
list; the script is the authority if this note and the script ever disagree):

1. Reads tab-separated rows, keeps only rows with at least 8 columns whose PIN (column 2)
   matches `[1-9]\d{5}`; other rows are silently skipped (no count is recorded).
2. Uses place (column 3), state (column 4), district (column 6) and sub-district
   (column 8); other columns are dropped. A blank sub-district falls back to the district.
3. Cleans place names only: strips trailing office suffixes (`H.O`, `S.O`, `B.O`, `D.C`,
   `E.C`, `Extension Counter`, case-insensitive) and collapses whitespace, so
   `Kalyan City H.O` becomes `Kalyan City`.
4. Renames three states: `Andaman & Nicobar Islands` → `Andaman and Nicobar Islands`,
   `Jammu & Kashmir` → `Jammu and Kashmir`, `Pondicherry` → `Puducherry`.
5. Moves Leh and Kargil from `Jammu and Kashmir` to `Ladakh`.
6. Interns states, districts and sub-districts into integer-indexed tables in first-seen
   order (every accepted row is interned, which is why the tables hold entries no PIN
   refers to), keeps **one** state/district/sub-district per PIN — the first row seen for
   that PIN in the input — and appends later place names for the same PIN, de-duplicated
   after cleaning and joined with `|`.
7. Emits compact JSON (`ensure_ascii=False`, no spaces) with PINs sorted by PIN, plus the
   `source` string, then gzip-compresses with `mtime=0`.

Other upstream spellings and values are retained as-is, including legacy names and
variant spellings (e.g. `Cuddapah`, and sub-district variants such as `Port Blair` /
`Portblair`), and `NA` sub-districts.

## What is not recorded (unknowns)

The repository and the artifact do **not** record:

- the upstream snapshot/release date, or the date the file was downloaded;
- the SHA-256 of upstream `IN.zip`, or of the extracted `IN.txt` used for the current
  artifact (the current artifact has no `source_input_sha256` field — see below);
- whether `IN.txt` was edited before building, and who built it.

Both the artifact and the builder first appear in this repository's history in commit
`2f6e9c73a49cfe8a14ba0062a91c2457e2d13a9c` (2026-11-30, merge of PR #26). That is a
commit date in this repo, **not** an upstream snapshot date, and must not be cited as one.
Because the upstream file is unidentified, the current artifact cannot be re-derived
byte-for-byte from a named upstream snapshot using only this repository, and its
completeness against upstream cannot be checked from repo evidence alone.

## Verifying the current artifact (offline)

```bash
sha256sum app/data/pincodes.json.gz
# 412c03e449b0cab354fdfa2a1a924c86519f3bcca2e36cbdd605ba8e38c65f70  (macOS: shasum -a 256)

python3 -c "import gzip, hashlib, json, pathlib; b = pathlib.Path('app/data/pincodes.json.gz').read_bytes(); raw = gzip.decompress(b); print(hashlib.sha256(raw).hexdigest()); d = json.loads(raw); print(d['source']); print(len(d['pins']), len(d['states']), len(d['districts']), len(d['subs']))"
# a2405179e9aa4d8dafc39d623c718869f9036f91d9bcfbf32adcbaccce43aad8
# GeoNames postal codes for India (CC BY 4.0), https://www.geonames.org
# 19238 36 658 10036

.venv/bin/python -m pytest tests/test_pincodes_provenance.py -q
```

The test pins the hashes and inventory above, so replacing the artifact fails loudly
until this note and the test constants are updated deliberately in the same change.

## Rebuilding (future, offline build step)

Downloading is a manual step done by a person; the builder never touches the network.

1. Download `IN.zip` from the source URL above. In the rebuild's PR/commit message,
   record: download date, the URL, and `sha256sum IN.zip` **before** unzipping.
2. Unzip to get `IN.txt`, and hash the exact bytes you will pass to the builder:
   `sha256sum IN.txt`. Do not edit `IN.txt` between hashing and building; if you must
   transform it, hash the transformed file and say so.
3. Trial-build to a temp output (does not touch the committed artifact), refusing any
   other input:

   ```bash
   python scripts/build_pincodes.py path/to/IN.txt \
       --output /tmp/pincodes.json.gz \
       --expected-input-sha256 <hash from step 2>
   ```

   On a hash mismatch the builder writes nothing. It prints `input_sha256=…` (the
   SHA-256 of the input bytes) and `output_sha256=…`; cross-check the latter with
   `sha256sum /tmp/pincodes.json.gz`, and the former against the `source_input_sha256`
   field inside the decompressed JSON.
4. Only when the trial output is accepted, rebuild in place (the default output is
   `app/data/pincodes.json.gz`) and, in the same change: update the hashes, sizes and
   inventory in this note and in `tests/test_pincodes_provenance.py`, record the step-1
   zip hash and download date here, and run the tests. Describe the change by
   hash/count deltas — a `.gz` diff is not reviewable as text.

Note: builds produced by the current builder embed `source_input_sha256`, which the
current committed artifact lacks. A rebuild from even an identical input therefore
differs from the current artifact by that field alone; the printed hashes make the
difference explicit rather than hidden. `mtime=0` removes the gzip timestamp, but
byte-identical output is only guaranteed for the same input, builder, and
Python/zlib — verify by hash, don't assume.

## Limitations

- **Static snapshot.** PINs, offices, districts and boundaries change over time; this
  file changes only when someone rebuilds it. No refresh schedule or owner is recorded.
- **Not verified as official or accurate.** This repo has not checked the data against
  an India Post master list, and GeoNames' file is itself a third-party listing of
  India Post offices. Treat results as suggestions to confirm with the owner, not proof
  that an address or PIN is correct.
- **One district per PIN.** Where later rows share a PIN, only their place names are
  kept; the first row's state/district/sub-district stands for the PIN.
- **Lossy cleaning.** Office suffixes are stripped from place names, and rows with a
  missing/short shape or a PIN not matching `[1-9]\d{5}` are dropped without a record.
- **Retained upstream quirks.** Variant spellings, legacy names, unreferenced table
  entries and `NA` sub-districts (1,002 PINs here) are kept as upstream had them.
