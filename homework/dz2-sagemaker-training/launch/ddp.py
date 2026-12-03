"""Task *: DDP of ddp/train_ddp.py on 1 and 2 Spot ml.m5.large nodes with Torchrun.

    python -m launch.ddp --nodes 1
    python -m launch.ddp --nodes 2

The image is the AWS PyTorch CPU training image (torch is not in tlc-prep). Every run is a paid
step: run each configuration once and build the efficiency table from DescribeTrainingJob.
"""
import argparse

from launch.common import (CONFIG, TOPIC, boto_session, latest, name, record, run_id, sdk_session, terraform_outputs,
                           training_tags)
from launch.train import channel, describe

PYTORCH = {"version": "2.10", "py_version": "py313"}


def build_trainer(role, session, nodes, where, region):
    from sagemaker.core import image_uris
    from sagemaker.core.training.configs import Compute, OutputDataConfig, SourceCode, StoppingCondition
    from sagemaker.train import ModelTrainer
    from sagemaker.train.distributed import Torchrun
    job = CONFIG["jobs"]["training"]
    image = image_uris.retrieve(framework="pytorch", region=region, instance_type=job["instance_type"],
                                image_scope="training", **PYTORCH)
    return ModelTrainer(
        sagemaker_session=session, role=role, training_image=image, base_job_name=name("ddp"),
        source_code=SourceCode(source_dir=str(TOPIC / "ddp"), entry_script="train_ddp.py"),
        distributed=Torchrun(process_count_per_node=1),
        compute=Compute(instance_type=job["instance_type"], instance_count=nodes, volume_size_in_gb=job["volume_gb"],
                        enable_managed_spot_training=True),
        stopping_condition=StoppingCondition(max_runtime_in_seconds=job["max_runtime_s"], max_wait_time_in_seconds=job["max_wait_s"]),
        output_data_config=OutputDataConfig(s3_output_path=where),
        hyperparameters={"epochs": 5, "batch-size": 512, "lr": 0.001, "seed": 42},
        tags=training_tags("train"),
    ), image


def main():
    p = argparse.ArgumentParser(prog="python -m launch.ddp")
    p.add_argument("--nodes", type=int, choices=[1, 2], required=True)
    a = p.parse_args()
    out = terraform_outputs()
    boto = boto_session()
    features = latest("features")
    run = run_id(f"ddp{a.nodes}")
    trainer, image = build_trainer(out["job_role_arn"], sdk_session(out["models_bucket"], boto), a.nodes,
                                   f"s3://{out['models_bucket']}/{run}/", CONFIG["region"])
    # ShardedByS3Key would need several files; with one Parquet file per split, DistributedSampler shards rows.
    trainer.train(input_data_config=[channel("train", features["features_uri"] + "train/", "File"),
                                     channel("valid", features["features_uri"] + "valid/", "File")])
    item = {"run": run, "ddp_nodes": a.nodes, "image": image, "features_version": features["features_version"],
            **describe(boto, trainer._latest_training_job.training_job_name)}
    record("training", item)
    print(f"{item['job_name']}: {item['instance_count']} x {item['instance_type']}, billable {item['billable_seconds']} s")


if __name__ == "__main__":
    main()
