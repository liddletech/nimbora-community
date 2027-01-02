# Persistence upgrade policy

## Supported direct upgrades

Starting with the 4.21 release series, the required migration tests cover one
stable version from each of the two preceding minor series. For 4.21.0 the
stable sources are **4.19.0 and 4.20.0**. Use a published stable target for
production data. A preview passing these tests does not make it stable.

When a series has multiple patches, CI selects the highest released patch
listed in the changelog. Only the exact selected versions have direct test
coverage. Check patch release notes before moving to the selected patch.
For older stable installations, upgrade in stages using supported intermediate
versions and verify each stage separately.

## Prerelease users

Alpha, beta and RC upgrades are best effort. Before crossing a minor version,
move to the stable release corresponding to your prerelease. If that stable
release is unavailable, keep the original installation and test on a copy.
Export in-memory resources before stopping the old container. Review the
[service-specific upgrade warnings](persistence.md#build-and-upgrade).

| Starting version | Recommended route to stable 4.21.0 once published |
| --- | --- |
| 4.19.0-beta.1 | Test migration to 4.19.0 first, then upgrade to 4.21.0 |
| 4.20.0-rc.1 | Test migration to 4.20.0 first, then upgrade to 4.21.0 |
| 4.19.0 or 4.20.0 | Direct to 4.21.0 |
| 4.18.0 | Verify the intermediate upgrade to 4.19.0 before continuing to 4.21.0 |

CI also checks the most recent earlier prerelease of the exact target
version, when one exists. This exercises services introduced during the
current development cycle. For example, RC.1 checks Beta.2 and stable
4.21.0 checks RC.1. The first alpha has only the two stable sources. For 4.22.0-alpha.1 these are 4.20.0 and 4.21.0. This
extra check does not extend the stable support window.

## Protect your data

1. Pause writes and create a [verified backup](persistence.md#build-and-upgrade).
   Keep the original volume, image tag and encryption key. Keep the key separate.
2. Restore into a fresh volume and start the target with the same settings.
   Check resource IDs, reads and writes, then restart and check again.
3. To roll back, stop the target and start the original image on the untouched
   volume or a fresh restore of its pre-upgrade backup. Never point an older
   image at an upgraded volume. Writes since the backup need separate handling.

## Optional historical checks

Once the workflow is on the default branch, select **Actions → Historical
Upgrade Verification → Run workflow**. Enter exact published versions without
a leading `v` and select whether to seed encrypted state. The default is
encrypted. The plaintext option tests the target harness's smaller plaintext
migration path. The target may still enable encryption after migration.

The diagnostic pulls only `liddletech/nimbora-community` images and runs the
target tag's persistence tests against disposable data. It requires both images,
the target Git tag and a compatible test script. An older harness may lack
support for a specific source or encryption mode. A passing diagnostic does
not add a required CI path or change the support policy. It publishes nothing.

To run the same example locally from this checkout with Docker, Git and Python 3,
first make sure you have the published target tag.

```bash
(
  set -euo pipefail
  source_version=4.19.0-beta.1
  target_version=4.19.0
  python3 scripts/upgrade_policy.py "$target_version" --source "$source_version"
  export SEED_IMAGE="liddletech/nimbora-community:$source_version"
  export LOCALSTACK_IMAGE="liddletech/nimbora-community:$target_version"
  export SEED_ENCRYPTED=1
  docker pull "$SEED_IMAGE"
  docker pull "$LOCALSTACK_IMAGE"
  work=$(mktemp -d)
  git archive "refs/tags/v$target_version" scripts | tar -x -C "$work"
  cd "$work"
  bash scripts/test_persistence.sh
)
```
