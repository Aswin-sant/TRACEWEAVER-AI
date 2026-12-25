# Addendum section M: status
| # | Workflow | Status | Note |
|---|---|---|---|
|1|Import synthetic complaints|Pass|seed and CSV|
|2|Extract indicators|Pass|regex, limited cases tested|
|3|Resolve entities|Partial|exact match; look-alikes are leads only|
|4|Temporal graph|Partial|date replay; no stored edge model|
|5|Reconstruct campaign|Pass||
|6|Challenge it|Pass|fixed rules|
|7|Benign false positive|Pass|stress test|
|8|Supporting and contradictory evidence|Partial|counter-points are rule findings|
|9|Simulate infrastructure mutation|Not built|only a hosting decoy|
|10|Re-evaluate|Partial|on decoy, upload, shared mark|
|11|Create investigation|Not built||
|12|Create verification task|Not built|gaps are listed only|
|13|Authorised decision|Partial|one shared login, no roles|
|14|Verify hashes|Pass||
|15|Evidence-backed report|Pass|PDF only; Tamil text will not render|
|16|Reproduce result|Pass|same code version and unchanged records|
