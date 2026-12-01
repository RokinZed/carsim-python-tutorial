# 验证范围

教程代码基于已有 CarSim 2024.1 原生批量调用流程整理。官方接口说明可在安装目录的 `Help/VS_SDK/VehicleSim_API.pdf` 中查看，第15页介绍 `vs_run`，第36页介绍错误消息读取。

## 历史检查

| 检查 | 结果 |
|---|---|
| 生成 `.par` 和 `.sim` | 通过 |
| 加载 CarSim 2024.1 DLL | 通过 |
| 独立示例完整动力学运行 | 2026-11-12 在 solver 许可检查处停止 |
| 解析与单位转换离线回归 | 使用历史13,093帧SI响应重构原生单位输入，恢复后各检查列最大误差为0 |

离线回归覆盖时间、位置、速度和加速度解析换算。完整动力学运行应在配置好许可的机器上验证。

## 本机最小验收

```powershell
python run_carsim.py --prepare-only
python run_carsim.py
```

检查任务目录中的 `native_status.json` 返回码为0，`validation.json` 状态为 `PASS`。程序检查数据有限、时间递增、位置单调、速度正值、道路覆盖和输出时间间隔。

## 标准库检查

仓库的离线检查用于捕捉参数表替换、列顺序、单位转换和错误单位被误接受等问题。它们可在具备Python的机器上运行。

```powershell
python -m unittest discover -s tests -v
```
