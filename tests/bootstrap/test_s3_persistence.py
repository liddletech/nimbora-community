import pytest

from localstack.constants import AWS_REGION_US_EAST_1
from localstack.utils.bootstrap import ContainerConfigurators, get_gateway_url


@pytest.fixture
def start_s3(tmp_path, container_factory, wait_for_localstack_ready, aws_client_factory):
    def start(enabled=True):
        container = container_factory(
            configurators=[
                ContainerConfigurators.random_container_name,
                ContainerConfigurators.random_gateway_port,
                ContainerConfigurators.mount_localstack_volume(tmp_path),
                ContainerConfigurators.env_vars(
                    {"SERVICES": "s3", "PERSISTENCE": "1" if enabled else "0"}
                ),
            ]
        )
        running = container.start()
        wait_for_localstack_ready(running)
        return running, aws_client_factory(endpoint_url=get_gateway_url(container)).s3

    return start


@pytest.fixture
def saved_s3_versions(start_s3):
    running, client = start_s3()
    bucket = "restart-example"
    options = {}
    if client.meta.region_name != AWS_REGION_US_EAST_1:
        options["CreateBucketConfiguration"] = {"LocationConstraint": client.meta.region_name}
    client.create_bucket(Bucket=bucket, **options)
    client.put_bucket_versioning(Bucket=bucket, VersioningConfiguration={"Status": "Enabled"})
    client.put_bucket_tagging(Bucket=bucket, Tagging={"TagSet": [{"Key": "env", "Value": "test"}]})
    key = {"Bucket": bucket, "Key": "example/key"}
    first = client.put_object(**key, Body=b"first", Tagging="env=test", Metadata={"owner": "dev"})
    second = client.put_object(**key, Body=b"second")
    marker = client.delete_object(**key)
    upload = client.create_multipart_upload(Bucket=bucket, Key="pending")
    part = client.upload_part(
        Bucket=bucket, Key="pending", UploadId=upload["UploadId"], PartNumber=1, Body=b"part"
    )
    running.shutdown()
    return key, first, second, marker, upload, part


def test_s3_recreation(saved_s3_versions, start_s3):
    key, first, second, marker, upload, part = saved_s3_versions
    bucket = key["Bucket"]
    running, client = start_s3(enabled=False)
    assert not client.list_buckets()["Buckets"]
    running.shutdown()

    running, client = start_s3()
    tags = [{"Key": "env", "Value": "test"}]
    assert client.get_bucket_tagging(Bucket=bucket)["TagSet"] == tags
    versions = client.list_object_versions(Bucket=bucket)
    assert versions["DeleteMarkers"][0]["VersionId"] == marker["VersionId"]
    assert versions["DeleteMarkers"][0]["IsLatest"]
    original = client.get_object(**key, VersionId=first["VersionId"])
    assert original["Body"].read() == b"first"
    assert original["Metadata"] == {"owner": "dev"}
    assert original["ETag"] == first["ETag"]
    assert client.get_object_tagging(**key, VersionId=first["VersionId"])["TagSet"] == tags
    assert client.get_object(**key, VersionId=second["VersionId"])["Body"].read() == b"second"

    client.complete_multipart_upload(
        Bucket=bucket,
        Key="pending",
        UploadId=upload["UploadId"],
        MultipartUpload={"Parts": [{"PartNumber": 1, "ETag": part["ETag"]}]},
    )
    for version in (first, second, marker):
        client.delete_object(**key, VersionId=version["VersionId"])
    running.shutdown()

    _, client = start_s3()
    assert client.get_object(Bucket=bucket, Key="pending")["Body"].read() == b"part"
    remaining = client.list_object_versions(Bucket=bucket)
    assert [version["Key"] for version in remaining["Versions"]] == ["pending"]
    assert not remaining.get("DeleteMarkers")
