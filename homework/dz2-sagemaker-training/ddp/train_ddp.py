"""Task * of homework 2: the same features, a small PyTorch MLP, data parallel (DDP) on CPU.

ModelTrainer(distributed=Torchrun()) starts one process per node (process_count_per_node=1 on
ml.m5.large) with the gloo backend; DistributedSampler gives each process its own shard of the
rows, and DDP averages the gradients with all-reduce after every batch. The log line
«epoch=<n>; seconds=<s>; train_mae=<x>;» feeds the efficiency table.
Runs locally too: torchrun --nproc_per_node=2 ddp/train_ddp.py --train-dir ... --valid-dir ...
"""
import argparse
import json
import os
import time

import numpy as np
import pandas as pd
import torch
import torch.distributed as dist
from torch.nn.parallel import DistributedDataParallel
from torch.utils.data import DataLoader, DistributedSampler, TensorDataset

NUMERIC = ["pickup_hour", "day_of_week", "pair_median_distance", "pair_trips", "pair_hour_median_speed", "pair_hour_trips"]
FLAGS = ["is_weekend", "is_rush_hour", "is_airport_trip"]


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--train-dir", default=os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    p.add_argument("--valid-dir", default=os.environ.get("SM_CHANNEL_VALID", "/opt/ml/input/data/valid"))
    p.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    p.add_argument("--epochs", type=int, default=5)
    p.add_argument("--batch-size", type=int, default=512)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--seed", type=int, default=42)
    return p.parse_args()


def tensors(folder, stats=None):
    df = pd.concat([pd.read_parquet(os.path.join(folder, f)) for f in sorted(os.listdir(folder)) if f.endswith(".parquet")])
    x = df[NUMERIC].astype("float32").fillna(0.0)
    if stats is None:
        stats = (x.mean(), x.std().replace(0, 1))
    x = (x - stats[0]) / stats[1]
    x = np.hstack([x.to_numpy(np.float32), df[FLAGS].astype("float32").to_numpy()])
    y = df["duration_min"].to_numpy(np.float32)[:, None]
    return TensorDataset(torch.from_numpy(x), torch.from_numpy(y)), stats


def main():
    a = parse_args()
    dist.init_process_group(backend="gloo")
    rank, world = dist.get_rank(), dist.get_world_size()
    torch.manual_seed(a.seed)
    train, stats = tensors(a.train_dir)
    sampler = DistributedSampler(train, num_replicas=world, rank=rank, shuffle=True, seed=a.seed)
    loader = DataLoader(train, batch_size=a.batch_size, sampler=sampler)
    model = DistributedDataParallel(torch.nn.Sequential(
        torch.nn.Linear(len(NUMERIC) + len(FLAGS), 64), torch.nn.ReLU(),
        torch.nn.Linear(64, 32), torch.nn.ReLU(), torch.nn.Linear(32, 1)))
    optimizer = torch.optim.Adam(model.parameters(), lr=a.lr)
    loss_fn = torch.nn.L1Loss()
    started = time.time()
    for epoch in range(1, a.epochs + 1):
        sampler.set_epoch(epoch)
        t0, total, rows = time.time(), 0.0, 0
        for xb, yb in loader:
            optimizer.zero_grad()
            loss = loss_fn(model(xb), yb)
            loss.backward()  # DDP all-reduces the gradients here
            optimizer.step()
            total, rows = total + loss.item() * len(xb), rows + len(xb)
        if rank == 0:
            print(f"epoch={epoch}; seconds={time.time() - t0:.2f}; train_mae={total / rows:.4f}; world={world};", flush=True)
    if rank == 0:
        valid, _ = tensors(a.valid_dir, stats)
        with torch.no_grad():
            mae = float(torch.mean(torch.abs(model.module(valid.tensors[0]) - valid.tensors[1])))
        os.makedirs(a.model_dir, exist_ok=True)
        torch.save(model.module.state_dict(), os.path.join(a.model_dir, "mlp.pt"))
        summary = {"world_size": world, "epochs": a.epochs, "seconds_total": round(time.time() - started, 2), "valid_mae": round(mae, 4)}
        with open(os.path.join(a.model_dir, "summary.json"), "w") as f:
            json.dump(summary, f)
        print(f"valid_mae={mae:.4f}; seconds_total={summary['seconds_total']}; world={world};", flush=True)
    dist.destroy_process_group()


if __name__ == "__main__":
    main()
