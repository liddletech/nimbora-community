# Container image reports

The Docker workflow scans the same image used by the parallel persistence
checks. It runs on pull requests and pushes to `main` and `release/*`,
release runs that need a fresh build, manual dispatch and every Monday at
06:17 UTC. The weekly build checks installed dependencies against current
advisories even when source files have not changed. It rebuilds the current
default branch. It does not scan previously published Docker Hub tags.

## Review a run

Open the Docker workflow summary for the image ID, local size, distinct
package records and findings by severity. Download the `image-reports`
artifact within 30 days.

| File | Contents |
| --- | --- |
| `summary.md` | Image measurements and finding counts |
| `packages.json` | Package type, name, version and package URL when available |
| `sbom.cdx.json` | CycloneDX software bill of materials |
| `trivy.sarif` | Findings for code scanning |
| `candidate.json` | CI-only record of the Git SHA, version tag and scanned image ID |

Each affected package occurrence contributes to the severity totals.
One advisory can affect multiple packages. The fix column counts findings
where Trivy reports a fixed version. Package records and SBOM components
may have different totals because of deduplication and component types.
The local image size is separate from compressed registry transfer size.

For `main` pushes, scheduled builds and manual runs on `main`, a separate
job uploads SARIF to GitHub code scanning. PR jobs have read-only repository
permissions. Pushes to release branches and `main` enforce the same
critical finding and inventory checks as releases. [Release previews and
tag runs](RELEASING.md#trusted-artifact-reuse) can reuse these verified reports
for up to 24 hours. Critical findings block promotion even without a listed fix. Other severities remain visible for review.
Scan, report or upload errors fail the corresponding job.

## Reproduce locally

On Linux x86-64 with Docker, Bash, curl, tar, sha256sum and jq, first
[build the release image](../README.md#test-4220-alpha2-locally). Then run:

```bash
bash scripts/install_trivy.sh target/tools
export LOCALSTACK_IMAGE=nimbora-community:4.22.0-alpha.2
PATH="$PWD/target/tools:$PATH" bash scripts/scan_image.sh
cat target/security/summary.md
```

The installer verifies a pinned Trivy release archive before extracting it.
With a compatible Trivy already on PATH, skip installation and run the scan
directly. The scanner uses the local Docker image ID and downloads advisory
databases as needed. Reports are under the ignored `target/security/`
directory. The intermediate `trivy.json` stays local to the scan environment.
Review it before sharing because it can include image configuration.

When updating the scanner, review the [Trivy releases](https://github.com/aquasecurity/trivy/releases),
update the version and Linux archive digest together in `scripts/install_trivy.sh`,
then validate the [report conversions](https://trivy.dev/latest/docs/configuration/reporting/).

## Reproduce the 4.21.0 baseline

From the repository root, use the [pinned scanner](#reproduce-locally),
Python 3.10 or newer and Docker with access to Docker Hub. This check also
downloads the public [4.21.0 release SARIF](https://github.com/liddletech/nimbora-community/releases/tag/v4.21.0).

```bash
export PATH="$PWD/target/tools:$PATH"
bash scripts/verify_security_baseline.sh
```

The script pulls the Linux AMD64 image by its [published digest](../ROADMAP.md#4210-security-inventory)
and checks the release SARIF against SHA-256
`19f2f5fc101d5c314e7ebf355f051579a49d2902167b93398cebfe8eafb5734d`.
It writes evidence under the ignored `target/security-4210-published/` directory.
Preserve the directory before rerunning if you need a historical copy.

- `image.txt` records the registry digest, platform and local Docker ID.
- `scanner.json` records Trivy and its vulnerability and Java database versions and update timestamps.
- `published.sarif` is the original report. `trivy.sarif`, `packages.json`, `sbom.cdx.json` and `trivy.json` come from the rescan.
- `baseline.json` maps each published high or critical occurrence to a remediation issue. It compares severity, advisory, package, installed version and SARIF location, retaining duplicate installations.

Review `only_in_rescan` and `only_in_release` separately. The image is immutable,
so changes between these reports can reflect scanner or advisory drift.
They do not demonstrate remediation. The check fails for a bad release checksum,
a mismatched image ID, a missing package family or inconsistent roadmap counts.

## Compare two image scans

After [building Alpha.2](../README.md#test-4220-alpha2-locally), run the
baseline command above first. Use the same Trivy binary and databases for
the candidate. Run scans sequentially because Trivy locks its local cache.

```bash
export PATH="$PWD/target/tools:$PATH"
TRIVY_SKIP_DB_UPDATE=true TRIVY_SKIP_JAVA_DB_UPDATE=true \
  LOCALSTACK_IMAGE=nimbora-community:4.22.0-alpha.2 \
  bash scripts/scan_image.sh target/security-4220-a2
python3 scripts/compare_image_scans.py \
  target/security-4210-published/trivy.json target/security-4220-a2/trivy.json
```

The comparison counts occurrences by severity, package type, package name
and advisory ID. A version change counts as retained if the finding remains.
A severity change moves the occurrence between rows. Review the detailed
critical and high rows before promotion. The separate release gate still
requires an inventory and zero critical findings.

## 4.22.0-alpha.2 runtime wheels

The Linux image builds downstream wheels marked `+nimbora.1`. The Dockerfile
pins the input wheel hashes and [the build script](../scripts/build_runtime_wheels.py)
regenerates their distribution records. Host installation requirements stay unchanged.

- [#67](https://github.com/liddletech/nimbora-community/issues/67) covers CVE-2026-144963.
  AWS CLI 1.46.3 (system) and 1.44.49 (application) cap docutils at 0.19.
  The image wheels instead require 0.23.2. This combination is maintained
  by the fork and falls outside upstream's supported dependency range.
- [#72](https://github.com/liddletech/nimbora-community/issues/72) covers CVE-2025-47273.
  Both copies of pip 26.3.1 include pkg_resources from setuptools 70.3.0.
  The build replaces that module from setuptools 78.1.1, adapts imports to
  pip's bundled libraries and updates its vendor list and CycloneDX inventory.

Run `bash scripts/test_runtime_dependencies.sh` to check both environments
without network access. It checks dependency consistency, AWS CLI startup,
request skeletons, manual page rendering and local wheel installation.
Repeat the scan comparison above on every refresh. Review these patches
before Alpha.3 and remove each one when upstream ships a compatible release.
Reinstalling stock pip or AWS CLI can undo the image changes.

### Local AMD64 scan comparison

Trivy 0.77.0 used the [Alpha.1 databases](#4220-alpha1-baseline-results)
for both local builds on January 2, 2027. The scan cleared two high findings for
docutils and one for setuptools. No new findings appeared.

| Local image ID prefix | Critical | High | Medium | Low | Unknown |
| --- | ---: | ---: | ---: | ---: | ---: |
| Alpha.1 `d072b881ca88` | 0 | 74 | 189 | 747 | 28 |
| Alpha.2 `2266491c6c3f` | 0 | 71 | 187 | 747 | 28 |

## 4.22.0-alpha.1 baseline results

On January 1, 2027, Trivy 0.77.0 used vulnerability DB schema 2 (updated
December 31, 2026 at 07:08:14 UTC) and Java DB schema 1 (updated December
31 at 01:04:18 UTC). The rescan reproduced all 74 high occurrences across
25 CVEs and 30 package names. Both docutils installations were counted.
The [13 remediation issues](../ROADMAP.md#4210-security-inventory) cover every occurrence.

The 4.21.0 rescan and local Alpha.1 build both had 0 critical, 74 high,
189 medium, 747 low and 28 unknown findings. No findings were added or
removed in the same-database comparison. Three high occurrences have listed
fixes subject to the [documented dependency constraints](#4210-beta2-security-review).

## 4.21.0 security review

On January 1, 2027, the local Linux AMD64 4.21.0 build and the published
RC.1 image had identical findings using the same Trivy databases. Both
had 471 distinct package records, zero critical, 74 high, 189 medium,
747 low and 28 unknown findings.

Of the high findings, 71 had no listed fix. The remaining three affect
two docutils installations and pip's bundled setuptools. The
[dependency constraints](#4210-beta2-security-review) still apply.
Check the report attached to the stable release for the published image.

## 4.21.0-rc.1 security review

On January 1, 2027, Trivy found no added or removed findings between the
published Linux AMD64 Beta.2 image and the local RC.1 build using the same
advisory databases. Both had 0 critical, 74 high, 189 medium, 747 low and
28 unknown findings. Both inventories contained 471 distinct package records.

Of the 74 high findings, 71 had no listed fix. The other three are the
two docutils installations and pip's vendored setuptools described in the
[Beta.2 review](#4210-beta2-security-review). The earlier comparison used
a different database. The [published RC.1 report](https://github.com/liddletech/nimbora-community/releases/tag/v4.21.0-rc.1) matched these counts.

## 4.21.0-beta.2 security review

On December 30, 2026, the published Linux AMD64 Beta.1 image and the local
Beta.2 build had identical findings with the same Trivy databases. Both had
zero critical and 73 high findings. The [original Beta.1 report](https://github.com/liddletech/nimbora-community/releases/tag/v4.21.0-beta.1)
recorded 74 high findings. Rescanning the unchanged baseline also produced
73, so the count difference does not establish a remediation.

The new summary groups high findings with listed fixes by package, installed
version, fix and advisory. It retains the occurrence counts. The 70 other
high findings have no listed fix in this scan.

| Advisory | Occurrences | Dependency constraint |
| --- | ---: | --- |
| CVE-2026-144963 | 2 | The system AWS CLI 1.46.3 and application AWS CLI 1.44.49 require docutils through 0.19. Trivy lists 0.23.1. Recheck both CLI dependency ranges before upgrading. |
| CVE-2025-47273 | 1 | pip 26.3.1 bundles setuptools 70.3.0. Trivy lists 78.1.1. Check the vendored version in the next pip release. Updating standalone setuptools leaves the bundled copy unchanged. |

## 4.21.0-beta.1 local scan

On December 30, 2026, the local Linux AMD64 Beta.1 and Alpha.12 images had
identical findings with the same Trivy databases. Both had zero critical
and 73 high findings, three with listed fixes. Beta.1 measured 1105 MiB
and contained 471 distinct package records.

## 4.21.0-alpha.12 local scan

On December 29, 2026, the local Linux AMD64 Alpha.12 and Alpha.11 images had
identical findings with the same Trivy databases. Both had zero critical
and 73 high findings, three with listed fixes. Alpha.12 measured 1105 MiB
and contained 471 distinct package records.

## 4.21.0-alpha.11 local scan

On December 29, 2026, the local Linux AMD64 Alpha.11 and Alpha.10 images had
identical findings with the same Trivy databases. Both had zero critical
and 73 high findings, three with listed fixes. Alpha.11 measured 1105 MiB
and contained 471 distinct package records.

## 4.21.0-alpha.10 local scan

On December 29, 2026, the local Linux AMD64 Alpha.10 and Alpha.9 images had
identical findings with the same Trivy databases. Both had zero critical
and 73 high findings, three with listed fixes. Alpha.10 measured 1105 MiB
and contained 471 distinct package records.

## 4.21.0-alpha.9 local scan

On December 29, 2026, the local Linux AMD64 Alpha.9 and Alpha.8 images had
identical findings with the same Trivy databases. Both had zero critical
and 73 high findings, three with listed fixes. Alpha.9 measured 1105 MiB
and contained 471 distinct package records.

## 4.21.0-alpha.8 local scan

On December 29, 2026, the local Linux AMD64 Alpha.8 image and the published
Alpha.7 image had identical findings with the same Trivy databases. Both had
zero critical findings and 73 high findings, three with listed fixes. Alpha.8
measured 1,105 MiB with 471 distinct package records.

## 4.21.0-alpha.7 local scan

The local Linux AMD64 Alpha.7 build and published Alpha.6 image had identical
findings with the same Trivy databases. Each had zero critical findings and
73 high findings, three with listed fixes. The Alpha.7 image measured
1,105 MiB with 471 distinct package records.

## 4.21.0-alpha.6 local scan

On December 28, 2026, the local Linux AMD64 Alpha.6 build and published
Alpha.5 image had identical findings with the same Trivy databases. Each
had zero critical findings and 73 high findings, three with listed fixes.
The Alpha.6 image measured 1,105 MiB with 471 distinct package records.

## 4.21.0-alpha.5 local scan

On December 28, 2026, the local Linux AMD64 Alpha.4 and Alpha.5 images
had identical findings with the same Trivy databases. Both had zero critical
findings and 73 high findings, three with listed fixes. The Alpha.5 build
measured 1,105 MiB with 471 distinct package records.

## 4.21.0-alpha.4 local scan

On December 28, 2026, the local Linux AMD64 Alpha.4 image and published
Alpha.3 image had identical Trivy findings using the same databases. Both
had zero critical findings and 73 high findings, three with listed fixes.
The Alpha.4 build measured 1,105 MiB with 471 distinct package records.

## 4.21.0-alpha.3 local scan

On December 28, 2026, the local Linux AMD64 Alpha.3 image and published
Alpha.2 image had identical findings with the same Trivy databases. Neither
image had critical findings. Both had 73 high findings, three with listed
fixes. The Alpha.3 image measured 1,105 MiB with 471 distinct package records.

## 4.21.0-alpha.2 local scan

On December 27, 2026, the published Linux AMD64 Alpha.1 image and local
Alpha.2 build were scanned with the same Trivy databases. Docker reported
1,245 MiB for Alpha.1 and 1,105 MiB for Alpha.2 on the same host. These
measurements are local image sizes, independent of registry compression.

| Severity | Alpha.1 | Alpha.2 | Removed | Added |
| --- | ---: | ---: | ---: | ---: |
| Critical | 0 | 0 | 0 | 0 |
| High | 118 | 73 | 45 | 0 |
| Medium | 236 | 165 | 71 | 0 |
| Low | 812 | 744 | 68 | 0 |
| Unknown | 34 | 34 | 0 | 0 |

The runtime no longer contains npm’s tar (21 high findings) or promzard
(one). The other 23 removed high findings were in Git, GnuPG, Perl, the
GnuTLS variant of libcurl and libexpat1. The build still verifies Node.js
with GnuPG and installs Kinesis Mock using npm. These counts describe the
runtime image only.

Three remaining high findings have listed fixes. Both the system AWS CLI
1.46.3 and application AWS CLI 1.44.49 require docutils 0.18.1 through 0.19.
Trivy lists 0.23.1. The third finding covers setuptools 70.3.0 bundled in
pip 26.3.1. Updating standalone setuptools leaves that copy unchanged.
Recheck upstream constraints before upgrading. The other 70 high findings
had no listed fix at scan time.

## 4.21.0-alpha.1 local scan

On December 27, 2026, the local Linux AMD64 Alpha.1 build passed the
critical severity gate. Trivy reported zero critical, 118 high, 236 medium,
812 low and 34 unknown findings. Of the high findings, 24 had listed fixes.
The scan image ID matched the build. Re-scan stable 4.20.0 against the
same advisory database when comparing dependency changes in Alpha.2.

## 4.20.0 security review

On December 25, 2026, Trivy scanned the local Linux AMD64 stable build and
the published RC.1 image with the same advisory database. All 1,200 findings
matched by advisory ID, package, installed version, severity and listed fix.
Each scan reported zero critical, 118 high, 227 medium, 812 low and 43 unknown
findings. The stable build passed the critical severity gate.

The 24 high findings with listed fixes still affect npm’s tar dependency,
the AWS CLI’s docutils dependency and pip’s bundled setuptools. See the
[RC.1 compatibility review](#4200-rc1-security-review). Review the hosted
scan before tagging the merge commit.

## 4.20.0-rc.1 security review

On December 24, 2026, Trivy scanned the local Linux AMD64 RC.1 build and
published Beta.1 image with the same database. All 1,181 findings matched
by advisory ID, package, installed version, severity and listed fix.
Both scans reported zero critical, 118 high, 227 medium, 812 low and 24
unknown findings.

Of the 118 high findings, 94 had no listed fix. The other 24 remain open.
We checked the installed dependency metadata before retaining these versions.

| Package | High findings with a listed fix | Compatibility check |
| --- | ---: | --- |
| tar 7.5.24 | 21 | Trivy lists 8.0.0 or 8.0.2. The bundled npm requires `^7.5.22`. |
| docutils 0.19 | 2 | Trivy lists 0.23.1. The installed AWS CLI requires versions from 0.18.1 through 0.19. |
| setuptools 70.3.0 | 1 | Trivy lists 78.1.1. pip 26.3.1 vendors this copy, so changing standalone setuptools would leave it in place. |

Review the hosted scan before tagging RC.1. Recheck the parent packages
and the outstanding findings before stable promotion.

## 4.20.0-beta.1 security review

The December 24, 2026 local Linux AMD64 scan matched the Alpha.7 report
by advisory ID, package, installed version, severity and listed fix.
Trivy reported zero critical, 118 high (24 with listed fixes), 224 medium,
812 low and 27 unknown findings. The image contained 638 package records.

## 4.20.0-alpha.7 security review

The local Linux AMD64 image includes Kinesis Mock. The December 23, 2026
Trivy scan reported zero critical, 118 high (24 with listed fixes), 224
medium, 812 low and 27 unknown findings. These counts match Alpha.6.

## 4.20.0-alpha.6 security review

Trivy scanned the local Alpha.6 and Alpha.5 Linux AMD64 images with the
same advisory database on December 23, 2026. Both scans reported zero
critical, 118 high (24 with listed fixes), 224 medium, 812 low and 27
unknown findings. All matched by advisory ID, package, installed version,
severity and listed fix. The five additional high findings relative to
the earlier Alpha.5 report affect packages in both images.

## 4.20.0-alpha.5 security review

The December 23, 2026 local Linux AMD64 scan matched the Alpha.4 report
by advisory ID, package, installed version, severity and listed fix.
Trivy reported zero critical, 113 high (24 with listed fixes), 223 medium,
812 low and 24 unknown findings across the image.

## 4.20.0-alpha.4 security review

Trivy scanned local Linux AMD64 builds of Alpha.4 and Alpha.3 using the
December 22, 2026 advisory database. All 1,172 findings matched by advisory
ID, package, installed version, severity and listed fix. Each scan reported
zero critical, 113 high (24 with listed fixes), 223 medium, 812 low and 24
unknown findings. See the [Alpha.1 dependency review](#4200-alpha1-security-review).

## 4.20.0-alpha.3 security review

The local Linux AMD64 Alpha.3 image and published Alpha.2 image had
identical Trivy results using the December 22, 2026 advisory database.
All 1,172 findings matched by advisory ID, package, installed version,
severity and listed fix. Each scan reported zero critical, 113 high
(24 with listed fixes), 223 medium, 812 low and 24 unknown findings.
See the [Alpha.1 dependency review](#4200-alpha1-security-review).

## 4.20.0-alpha.2 security review

Trivy scanned the local Linux AMD64 Alpha.2 image and published Alpha.1
using the December 22, 2026 database. All 1,172 findings matched by advisory
ID, package, installed version, severity and listed fix. Each scan reported
zero critical, 113 high (24 with listed fixes), 223 medium, 812 low and 24
unknown findings. See the [Alpha.1 dependency review](#4200-alpha1-security-review).

## 4.20.0-alpha.1 security review

Trivy scanned the local Linux AMD64 alpha.1 image and the published 4.19.0
image using the December 22, 2026 advisory database. All 1,172 findings
matched by advisory ID, package, installed version, severity and listed fix.
Both scans reported zero critical, 113 high, 223 medium, 812 low and 24
unknown findings. Of the 24 high findings with listed fixes, 21 involve
`tar`, two involve the AWS CLI dependency `docutils` and one involves
`setuptools`. Review these dependencies and the hosted report before release.

## 4.19.0 security review

The local Linux AMD64 4.19.0 build and published RC.1 image were scanned
with the same December 21, 2026 Trivy database. All 1,168 findings matched
by advisory ID, package, installed version, severity and listed fix. Both
images had zero critical, 104 high, 227 medium, 812 low and 25 unknown
findings. The [RC.1 dependency review](#4190-rc1-security-review) explains
the 22 high findings with listed fixes. Review the hosted scan before
creating the stable tag.

## 4.19.0-rc.1 security review

Trivy scanned the published beta.1 image and the local Linux AMD64 RC.1
build with the same advisory database dated December 21, 2026. Both
reported zero critical, 104 high, 227 medium, 812 low and 25 unknown
findings. All 1,168 occurrences matched by advisory ID, package, installed
version, severity and listed fix.

Of the 104 high findings, 82 had no listed fix. The other 22 remain open.

- 21 concern tar 7.5.24. The listed fixes require tar 8. The
  [npm 12.2.3 package](https://registry.npmjs.org/npm/12.2.3) declares
  `^7.5.22`. The registry had no newer compatible tar 7 release at review time.
- One concerns setuptools 70.3.0 bundled inside
  [pip 26.3.1](https://pypi.org/project/pip/26.3.1/). Updating standalone
  setuptools would leave that copy in place. Recheck pip's bundled version
  when a new release is available.

Keep the runtime pins for this candidate. Review the hosted preview's
fresh scan before tagging. The scanner now stops on Docker inspection
failure so the original image error is visible.

## 4.19.0-beta.1 security review

Trivy reported zero critical, 104 high (22 with fixes), 227 medium, 812 low
and 25 unknown findings on the local Linux AMD64 image. The cached scan
matched alpha.3 by vulnerability ID, package, installed version, severity
and listed fix. Recheck with the release workflow’s current database before
publishing.

## 4.19.0-alpha.3 security review

Trivy scanned the local Linux AMD64 image using the cached advisory database.
Findings matched alpha.2 by vulnerability ID, package, installed version,
severity and listed fix. The scan reported zero critical, 104 high (22 with
fixes), 227 medium, 812 low and 25 unknown findings. Refresh the scan
before release.

## 4.19.0-alpha.2 security review

The local Linux AMD64 preview matched the alpha.1 report by vulnerability ID,
package, installed version, severity and listed fix. Trivy reported zero
critical, 104 high (22 with fixes), 227 medium, 812 low and 25 unknown
findings with the cached advisory database. Refresh the scan before release.

## 4.19.0-alpha.1 security review

On December 21, 2026, Trivy scanned the [published 4.18.0 image](https://github.com/liddletech/nimbora-community/releases/tag/v4.18.0)
and local Linux AMD64 alpha.1 image with the same advisory database.
Both had zero critical, 104 high, 227 medium, 812 low and 25 unknown
findings. Vulnerability IDs, package names, installed versions, severities
and listed fixes matched, including the Java and OS packages.

Of the 104 high findings, 21 list tar 8 fixes. The installed npm 12.2.3
declares tar `^7.5.22` and bundles the patched tar 7.5.24 in this image.
The remaining high finding with a listed fix concerns setuptools 70.3.0
vendored by pip 26.3.1. A standalone setuptools upgrade leaves that copy
in place. Keep these findings visible and recheck upstream releases before
stable promotion. No dependency versions changed for alpha.1.

### Maven downloads

The builder verifies the KCL manifests and [installer JARs](../scripts/lpm-maven.sha256)
against pinned SHA-256 hashes. The installer hashes come from the verified
4.18.0 release line. When a version changes, verify the new artifact and
update the manifest before rebuilding. The builder tries the alternate
Maven Central endpoint after a download failure, uses curl backoff for
transient errors and keeps the working endpoint for subsequent files.
A checksum mismatch fails the build. BuildKit caches verified artifacts
by digest and rechecks them before reuse. The final installation step
reads Maven artifacts from a read-only mount. Java and other non-Maven
downloads still need network access.

## 4.18.0 stable build

The December 20, 2026 local Linux AMD64 scan matched the local RC.1 findings
by vulnerability ID, package, installed version, severity and listed fix.
Trivy reported zero critical, 104 high, 227 medium, 812 low and 16 unknown
findings. Fixes were listed for 22 high, eight medium and four low findings.
Use the hosted report to review the image selected for publication.

## 4.18.0-rc.1 local scan

On December 20, 2026, Trivy scanned the local Linux AMD64 candidate and
the published 4.18.0-beta.1 image with the same advisory database. Both
had zero critical, 104 high, 227 medium, 812 low and 16 unknown findings.
The vulnerability IDs, affected packages, installed versions, severities
and listed fixes matched across both images. Trivy listed fixes for 22 high,
eight medium and four low findings. Review the hosted scan before tagging.

## 4.18.0-beta.1 local scan

The December 19, 2026 Linux AMD64 build had zero critical, 104 high,
227 medium, 812 low and 16 unknown findings. Trivy listed fixes for
22 high, eight medium and four low findings. The counts for critical
through low match the alpha.2 local scan. Review the hosted preview
before tagging.

## 4.18.0-alpha.2 local scan

The December 19, 2026 Linux AMD64 scan reported zero critical, 104 high,
227 medium and 812 low findings. Of these, 22 high, eight medium and four
low findings had listed fixes. These counts match the published alpha.1
report. Review the hosted preview before tagging. No dependency pins
changed for the three new persistence adapters.

## 4.18.0-alpha.1 security review

Compare the published 4.17.0 image and the candidate with the same Trivy
database. The original release report used a different scan environment.
Use the [published digest](https://github.com/liddletech/nimbora-community/releases/tag/v4.17.0)
to select the baseline.

```bash
baseline=liddletech/nimbora-community@sha256:c073fc31f51c78aa0b68aa56898c52aa339a3512615a9290fd2679f62b9b5ab0
docker pull "$baseline"
LOCALSTACK_IMAGE="$baseline" PATH="$PWD/target/tools:$PATH" bash scripts/scan_image.sh target/security-4180-baseline
LOCALSTACK_IMAGE=nimbora-community:4.18.0-alpha.1 PATH="$PWD/target/tools:$PATH" bash scripts/scan_image.sh target/security-4180-alpha1
```

The build verifies SHA-512 digests for glob 13.0.7 and minimatch 10.2.6.
The runtime check verifies the versions against npm 12.2.3's dependency
ranges and exercises both packages offline. Pygments is pinned to 2.21.0.

### Local comparison on December 18, 2026

| Severity | Published 4.17.0 report | 4.17.0 local rescan | Alpha.1 local scan | Alpha.1 with a fix |
| --- | ---: | ---: | ---: | ---: |
| Critical | 0 | 0 | 0 | 0 |
| High | 102 | 102 | 102 | 22 |
| Medium | 226 | 217 | 216 | 8 |
| Low | 813 | 813 | 812 | 4 |

Comparing the two local scans by vulnerability ID, package and severity
shows two removals and no additions. The removed findings were
`CVE-2026-118773` in glob and `CVE-2026-4539` in Pygments. The minimatch
patch stays within npm's declared range. Its two reported medium findings
remain open. Review the hosted results again before tagging.

Both local scans list 22 high findings with fixes. Twenty-one require
tar 8 while npm declares tar 7. The other is setuptools 70.3.0 in pip's
vendored dependency inventory. Updating standalone setuptools leaves that
copy in place. Recheck npm and pip upstream releases before the next review.
Keep the AWS CLI and botocore pins aligned when evaluating SDK changes.

## 4.17.0 stable build

The local Linux AMD64 scan on December 18, 2026 reported zero critical,
102 high and 217 medium findings, matching the local RC.1 counts. Of these,
22 high and nine medium findings had a listed fix. The hosted RC.1 preview
reported zero critical, 100 high and 205 medium findings. Use the stable
preview report for the promotion decision and check the published report
against the release digest.

## 4.17.0-rc.1 scan

On December 18, 2026, the local AMD64 RC.1 scan matched the local beta.1
scan by vulnerability ID, package, installed version, severity, available
fix and occurrence count. Both reported zero critical, 102 high and 217
medium findings. Of the 22 high findings with fixes, 21 affect tar and
one affects bundled setuptools. The [beta.1 dependency review](#4170-beta1-dependency-review)
describes the compatibility constraints. Compare the hosted RC.1 report
with this baseline before tagging.

## 4.17.0-beta.1 dependency review

The AMD64 build updates the Kinesis client to checksum-pinned Guava
33.7.2-jre and refreshes Werkzeug, requests, idna, joserfc, h2 and hpack.
Local Trivy results on December 18, 2026 include repeated package findings.

| Severity | Alpha.5 | Beta.1 | Beta.1 with a fix |
| --- | ---: | ---: | ---: |
| Critical | 0 | 0 | 0 |
| High | 103 | 102 | 22 |
| Medium | 223 | 217 | 9 |

Of the 22 high findings with fixes, 21 require tar 8 outside npm's declared
tar 7 range. One affects a bundled copy of setuptools 70.3.0.
The remaining medium findings with fixes include
AWS CLI, which shares a botocore version constraint with the emulator.
Check SDK compatibility before changing that pin. Compare the hosted scan
with these local results before publishing.

## 4.17.0-alpha.2 dependency changes

- The AMD64 Lambda runtime moves from v0.1.41-pre to v0.3.7. Verify the
  [binary digest](../scripts/lambda-init.sha256) against the
  [upstream release](https://github.com/localstack/lambda-runtime-init/releases/tag/v0.3.7)
  when changing the version.
- The image pins npm 12.2.3 and updates its bundled tar to 7.5.24 within
  npm's declared range. Review this override when updating npm.
- JSONata and Kinesis use Jackson 2.18.11. The Kinesis patch verifies
  [Jackson](../scripts/kcl-jackson.sha256) and [Netty](../scripts/kcl-netty.sha256)
  checksums. If Maven Central fails after retries, the installer tries the
  Google mirror with the same digests. A checksum mismatch fails the build.
- System pip 26.3.1 refreshes its bundled Python libraries. The Debian
  build also upgrades installed libc, zstd and login packages.

Run `bash scripts/test_runtime_dependencies.sh` against the local image
before comparing the reports. The script checks the Lambda binary digest,
npm packaging, JSONata evaluation, Kinesis JSON parsing and Netty TLS.

### Local comparison on December 16, 2026

Trivy 0.77.0 scanned the published alpha.1 image and the local AMD64
alpha.2 build with the same advisory database. Counts represent affected
package occurrences. Review the hosted scan again before publication.

| Severity | Alpha.1 | Alpha.2 | Alpha.2 with a reported fix |
| --- | ---: | ---: | ---: |
| Critical | 0 | 0 | 0 |
| High | 163 | 99 | 23 |
| Medium | 234 | 178 | 15 |
| Low | 822 | 813 | 5 |
| Unknown | 75 | 74 | 0 |

Of the 23 high findings with reported fixes, 21 require tar 8 outside
npm 12.2.3's declared range. The others concern pip's vendored setuptools
and Kinesis's Guava JAR. Trivy lists an Android Guava fix for the JRE
artifact. Review upstream compatibility before replacing these components.

## 4.16.0 local scan

The December 16, 2026 Linux AMD64 build passed the zero-critical release
check. Trivy 0.77.0 found 152 high-severity package occurrences across
91 distinct advisory IDs. Of these occurrences, 78 had a reported fix.
The largest groups with fixes were Go binaries (35), Node packages (22)
and Java archives (13). Review the reports for the actual release workflow
before approving publication. Its image and advisory database may differ
from this local build.

## Alpha.4 remediation

The alpha.3 scan reported three critical package occurrences. Alpha.4
updates Certifi, replaces the bundled Kinesis Netty modules in the main
Docker image and omits the unused `pixz` utility that brought in
`libarchive` and `libxml2`. Use `xz` for XZ compression in this image.

The local Linux amd64 comparison on 2026-12-15 used Trivy 0.77.0 with the
same cached advisory databases and no finding exclusions.

| Finding severity | Alpha.3 | Alpha.4 | Alpha.4 with a reported fix |
| --- | ---: | ---: | ---: |
| Critical | 3 | 0 | 0 |
| High | 202 | 152 | 78 |
| Medium | 273 | 235 | 71 |
| Low | 833 | 822 | 14 |
| Unknown | 80 | 80 | 8 |

Prioritize the remaining high findings with reported fixes. The scan
attributes 35 to Go binaries, 22 to Node packages, 13 to Java archives,
five to Python packages and three to Debian packages. Check the component
that ships each dependency before choosing a replacement. These results
describe the tested builds. Rebuilding with updated upstream artifacts or
advisories can change the counts.

The pinned `kclpy-ext` wheel contains Netty 4.2.16.Final. During the
Docker build, each of its 11 matching modules is replaced with the same
module at 4.2.22.Final from Maven Central, verified against
[`scripts/kcl-netty.sha256`](../scripts/kcl-netty.sha256). The build stops
if the expected input modules change. Source installations outside Docker
still use the wheel's bundled Java libraries. Retire this override once
a reviewed upstream wheel includes the fixes. When updating the wheel,
review all bundled modules and run the offline client check.

```bash
export LOCALSTACK_IMAGE=nimbora-community:4.16.0-alpha.4
bash scripts/test_runtime_dependencies.sh
PATH="$PWD/target/tools:$PATH" bash scripts/scan_image.sh target/security-alpha4
```

Use separate output directories when comparing images. Rescan both
images with the same scanner and advisory databases for a fair comparison.
The scan covers the main Docker image. The host environment and separate
S3-only image have different inventories.
