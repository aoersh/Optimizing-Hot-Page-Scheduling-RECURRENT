# 阶段 4：MLP 训练与离线评估

## 实现与冻结配置

阶段 4 使用 `configs/phase4_mlp.json` 冻结论文网络和训练参数：六维输入、
`6 -> 32 -> 16 -> 3` 全连接网络、隐藏层 ReLU、线性输出、He normal 初始化、MSE、
Adam、学习率 `1e-3`、全批训练 200 epochs。输入与三维标签分别按训练集拟合 Z-score，
避免三个输出的量纲差异使迁移页数支配损失。

实现不依赖第三方 Python 包。`analysis/train_phase4_mlp.py` 保存模型、输入/输出 scaler、
训练曲线、数据 SHA-256 和离线评估；`analysis/predict_phase4_mlp.py` 可独立加载 checkpoint，
对输出执行有限值检查、四舍五入和配置边界裁剪，同时报告原始值和生效值。
`parampredictor.pt` 沿用论文文件名，但内容是版本化 JSON，不是 PyTorch pickle。

运行入口：

```bash
scripts/run_phase4_training.sh \
  /home/hjy/projects/HotPageScheduling-results/phase3-expanded-socket1-W21-dataset.jsonl \
  /home/hjy/projects/HotPageScheduling-results/phase4-expanded-socket1-W21
```

不带参数时使用当前 40 条、8 场景扩展数据集；历史 30 条首轮结果仍可通过显式路径复现。

## 首轮结果

2026-09-10 使用阶段 3 的 30 条最低训练记录完成首轮训练。固定种子 `20260910` 后，
按 `workload/ratio/scenario` 整组切分，25 条训练记录来自 5 个场景，5 条验证记录全部来自
留出的 `W27/75:25/node2-to-node0-1`，同一场景的重复没有跨集合泄漏。数据 SHA-256 为
`1925dfa6e5211eae876ca7da339aa97f3826e860f7203a6d853c7c0671a30410`。

| 输出 | MLP MAE | MLP RMSE | 训练集均值 MAE | 训练集均值 RMSE |
|---|---:|---:|---:|---:|
| `max_migrations` | 45.862 | 67.813 | 89.600 | 89.600 |
| `access_diff_threshold` | 0.155 | 0.170 | 0.200 | 0.200 |
| `migration_interval_ms` | 16.150 | 16.176 | 16.000 | 16.000 |

5 条验证预测均未触发边界裁剪。MLP 在迁移页数和阈值上优于均值基线，但迁移间隔略差，
所以尚不能判定模型整体优于简单基线。标准化训练 MSE 从 1.532 降到 0.008；验证 MSE
在 epoch 40 为 1.113，之后回升至 epoch 200 的 1.439，表明当前小数据集存在过拟合。

## 当前判定

训练、保存、独立加载推理和确定性复现已通过；按场景留出也已避免重复样本泄漏。但六个
socket0 场景各只有五条记录，一次单场景留出不足以形成稳健泛化结论，且三个输出未全部
优于均值基线。因此阶段 4 当前为“已开始，工程链路完成”，尚未通过最终效果验收。
六折 leave-one-scenario-out 已于 2026-09-11 完成。固定 200 epochs 时三个输出均差于
均值基线；诊断性的 20 epochs 也只有阈值优于基线。六维输入中另有三维在全部样本中为
常量，严格结果和原因审计见 `docs/progress-2026-09-11.md`。完整 socket1 数据矩阵和更多
独立窗口仍是提高场景覆盖的首选数据增强，当前模型不直接放行到阶段 5。

后续加入 socket1 W21 的两个 ratio 后，数据集扩展为 40 条、8 场景，`avg_n1` 和
`imbalance_ratio` 不再恒定。但八折留出下固定 200 epochs 仍只有迁移页数 MAE 略优于
均值基线，阈值和迁移间隔未通过。详见 `docs/progress-2026-09-14.md`。这进一步确认需要
补充 W23/W27 的 socket1 标签类型，而不是仅增加相同标签的重复数。
