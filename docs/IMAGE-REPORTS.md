# Container image reports

The Docker workflow scans the local image that passed its persistence
checks. It runs on pull requests and pushes to `main` and `release/*`,
version tags starting with `v`, manual dispatch and every Monday at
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

Each affected package occurrence contributes to the severity totals.
One advisory can affect multiple packages. The fix column counts findings
where Trivy reports a fixed version. Package records and SBOM components
may have different totals because of deduplication and component types.
The local image size is separate from compressed registry transfer size.

For `main` pushes, scheduled builds and manual runs on `main`, a separate
job uploads SARIF to GitHub code scanning. PR jobs have read-only repository
permissions. A finding does not fail the build during alpha.3. Installation,
scan, report or upload errors fail the corresponding job. Review findings
and record remediation decisions before setting any release threshold.

## Reproduce locally

On Linux x86-64 with Docker, Bash, curl, tar, sha256sum and jq, first
[build the alpha](../README.md#test-4160-alpha3-locally). Then run:

```bash
bash scripts/install_trivy.sh target/tools
export LOCALSTACK_IMAGE=nimbora-community:4.16.0-alpha.3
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
