# Inactive upstream workflows

GitHub Actions runs files in `.github/workflows`. These four files are
historical references for possible multi-account and multi-region testing,
S3-specific images, Podman, and Docker Hub description publishing.
They reference upstream repositories, secrets or retired workflows.
Review and adapt their behavior before enabling any replacement.

The actions directory preserves the two unused upstream image helpers.
Active workflows build directly with Docker.
