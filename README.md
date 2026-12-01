# CarSim Python 调用教程

用 Python 加载 CarSim 原生求解器，输入道路高程和目标速度，获得车辆响应。适合刚装好 CarSim、希望开始批量道路响应仿真的同学。

最小案例采用 **300 m 平路、20 m/s 目标速度、P3 D-Class Sedan 车辆模板**。脚本负责生成 `.par` 和 `.sim`，调用 DLL，保存原始输出，并转换为 SI 单位。

## 环境要求

| 项目 | 要求 |
|---|---|
| 系统 | Windows 64 位 |
| Python | 64 位 Python 3.9 或更新版本，调用脚本使用标准库 |
| CarSim | 本示例的来源版本为 2024.1，其他版本需核对 API 与模板兼容性 |
| 许可 | CarSim solver 许可可用，CarSim Browser 或 License Manager 正常运行 |
| 车辆模板 | 仓库提供一个历史实验使用的完整 P3 参数模板 |

CarSim 软件和 solver 许可由每位使用者在自己的电脑上配置。首次使用建议先在 CarSim GUI 中运行一个自带案例。

## 第一步，获取仓库

获得私有仓库访问权限后，在 GitHub 页面点击 **Code → Download ZIP** 并解压，也可以使用 Git 克隆。进入含有 `run_carsim.py` 的目录，在该目录打开 PowerShell。

```powershell
python -c "import sys, struct; print(sys.executable); print(sys.version); print(struct.calcsize('P') * 8)"
```

最后一行应为 `64`。

## 第二步，填写本机配置

```powershell
Copy-Item .\config.example.json .\config.json
```

打开 `config.json`，修改 `dll` 和 `data_dir` 为本机路径。示例目录仅供填写参考。

```json
{
  "dll": "C:/CarSim2024.1/CarSim2024.1_Prog/Programs/solvers/carsim_64.dll",
  "data_dir": "C:/CarSim2024.1/CarSim2024.1_Data",
  "template": "templates/P3_D_Class_D_Class_Sedan__V00.par",
  "road_csv": "inputs/road_flat.csv",
  "speed_csv": "inputs/speed_20ms.csv",
  "output_root": "runs",
  "timestep_s": 0.0005,
  "output_every_steps": 2,
  "simulation_time_limit_s": 120,
  "wall_timeout_s": 180
}
```

相对路径以 `config.json` 所在目录为基准。`config.json` 和运行输出目录已加入 `.gitignore`，便于每个人维护自己的环境。

## 第三步，运行最小案例

先生成输入文件，检查终端打印的任务目录。

```powershell
python .\run_carsim.py --prepare-only
```

再启动一次独立仿真。

```powershell
python .\run_carsim.py
```

每次执行创建新的 `runs/run_日期_时间_随机标识/`。运行结束后，检查以下结果。

| 文件 | 成功时应看到的内容 |
|---|---|
| `native_status.json` | `return_code` 为 `0`，记录实际 solver 版本 |
| `validation.json` | `status` 为 `PASS`，终止路程接近 300 m |
| `raw.csv` 与 `raw.vs` | 原生时间序列及测点、单位说明 |
| `response_si.csv` | 已换算为 m、s、m/s、m/s² 的响应 |
| `run.log` | CarSim 运行和终止信息 |

默认积分步长为 0.5 ms，输出间隔为 1 ms。平路案例用于检查调用流程，垂向振动幅值可能很小。300 m 路程以 20 m/s 行驶约需 15 s 仿真时间，实际墙钟耗时还包含初始化和文件读写。

## 第四步，换成自己的路面和速度

道路文件的列名为 `station_m,elevation_m`，单位均为 m，位置从 0 开始并严格递增。例如以下片段展示高程输入格式。

```csv
station_m,elevation_m
0,0
0.1,0.0003
0.2,0.0005
```

完整道路文件的最后一个位置决定仿真长度。速度文件使用 `station_m,speed_ms`，需要覆盖整个路段。脚本自动把 m/s 转成 CarSim 速度表的 km/h。

```csv
station_m,speed_ms
0,20
100,22
200,20
300,20
```

把新文件路径写入 `config.json` 后再次运行。车辆驾驶员跟踪输入的目标速度，评价时应使用输出中的实际速度、加速度和旅行时间。脚本同时保存 `command_speed_ms`，便于检查跟踪误差。

## 输出单位与配准

| 原生通道 | 原生单位 | SI 转换 |
|---|---|---|
| `Time` | s | 直接保留 |
| `Station` | m | 直接保留 |
| `Vx` | km/h | 除以 3.6 |
| `Ax`、`Az` | g | 乘以 9.80665 |

脚本先检查 `raw.vs` 中的单位再转换。`Station` 是车辆原点在路径上的坐标，`Az` 是车辆瞬时质心垂向加速度。相位敏感的路面反演需要进一步核查原点、质心和轮接触点之间的几何关系。

## 常见问题

| 现象 | 处理方式 |
|---|---|
| 提示需要运行中的 CarSim Browser 或 License Manager | 启动相应程序并检查 solver 许可，再执行最小案例 |
| DLL 找不到或 WinError 193 | 核对 DLL 路径、64 位 Python 和依赖库安装 |
| 模板参数不兼容 | 在当前 CarSim 版本中跑通 GUI 案例，导出完整 echo `.par`，更新 `template` |
| CSV 存在但路程不足 | 查看 `run.log` 中的终止原因与实际速度 |
| 振动量级不合理 | 检查 `raw.vs` 的单位、测点及 g→m/s² 换算 |
| 原生进程长时间无响应 | 检查许可和日志，超过配置中的墙钟时间会记录 `TIMEOUT` |

## 进一步阅读

- [完整调用原理、参数表、空间重采样与批量运行](docs/tutorial.md)
- [P3 模板来源和替换方式](templates/README.md)
- [交给 Codex 的执行任务](docs/codex-task.md)
- [验证范围和检查方法](docs/validation.md)

## 验证状态

历史数据集已使用同类 DLL 接口完成 CarSim 2024.1 仿真。这个独立示例在 2026-11-12 完成了参数生成、DLL 加载和历史响应的解析换算检查，当时的新仿真在 solver 许可检查阶段停止。每台新电脑仍需以自己的 `validation.json` 验证完整运行。

本仓库面向课题组内部教程交流。CarSim 及其相关厂商文件的使用条件以安装版本的许可为准。
