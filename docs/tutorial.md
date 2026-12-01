# CarSim Python 调用原理与排错

## 1. 实际调用链

```text
完整车辆模板.par + 路面高程 z(s) + 目标速度 v_cmd(s)
    -> 本次 input.par
    -> run.sim
    -> Python ctypes 加载 carsim_64.dll
    -> vs_run(run.sim)
    -> raw.csv + raw.vs + run.log
    -> 单位转换和有效性检查
    -> response_si.csv
```

官方 `VehicleSim_API.pdf` 第 15 页给出的接口为 `int vs_run(const char *simfile)`，返回值 `0` 表示正常结束。第 36 页给出了错误消息读取接口。

```python
import ctypes

solver = ctypes.CDLL(dll_path)
solver.vs_run.argtypes = [ctypes.c_char_p]
solver.vs_run.restype = ctypes.c_int
solver.vs_get_error_message.argtypes = []
solver.vs_get_error_message.restype = ctypes.c_char_p

return_code = solver.vs_run(str(simfile_path).encode("utf-8"))
error_message = solver.vs_get_error_message()
```

附带程序在独立子进程中加载 DLL。一个任务结束后该进程退出，便于隔离原生状态。主进程默认设置 180 s 墙钟超时，超时状态与所有已生成日志保留在任务目录中。较长路段可按实际需要修改 `wall_timeout_s`。

`.sim` 的主要内容如下。示例中的路径由程序填入绝对路径，文件路径中的双反斜杠沿用本项目已经成功执行的格式。

```text
SIMFILE
INPUT C:\\work\\case001\\input.par
ECHO C:\\work\\case001\\echo.par
FINAL C:\\work\\case001\\end.par
LOGFILE C:\\work\\case001\\run.log
ERDFILE C:\\work\\case001\\raw.csv
DATADIR C:\CarSim2024.1\CarSim2024.1_Data
DLLFILE C:\CarSim2024.1\CarSim2024.1_Prog\Programs\solvers\carsim_64.dll
END
```

## 2. 车辆参数模板

模板需要包含模型布局、质量、惯量、悬架、轮胎、驾驶员和道路等完整参数。软件 GUI 完成一次有效运行后生成的完整 echo 文件，可以作为模板来源。使用完整模板有利于保存车型配置，并检查外部文件依赖。

本包采用原实验的 `P3_D_Class_D_Class_Sedan__V00`。它属于 P3 D-Class Sedan 平台，是已生成的第 0 个扰动车辆。相对当时的基础模板，质量倍率为 1.038888889，阻尼为 0.94，弹簧为 1.002777778，轮胎垂向刚度为 0.97。它具有明确车辆 ID，适合验证调用和复现该 variant。

本次检查确认模板包含 `MODEL_LAYOUT I_I`、完整参数和独立的结尾 `END`，未发现带路径的 `PARSFILE` 或 `INCLUDE` 引用。模板来自已有实验的 P3 平台，其 SHA256 记录在 templates/README.md 中。

示例程序只在生成的任务副本中替换路面表、速度表、终止条件和输出设置。换成其他车型时，应检查它的驾驶员控制模式和道路布局是否适用。

## 3. 路面和速度怎样输入

### 路面高程

`road_csv` 的两列为 `station_m,elevation_m`，单位均为 m。纵向位置从 0 开始并严格递增。

```text
ROAD_ZS_TABLE(1) LINEAR_FLAT
 0.000000, 0.000000000
 0.100000, 0.001200000
 0.200000, 0.001500000
 ...
ENDTABLE
```

最后一个位置决定本次道路长度，程序据此设置 `SEGMENT_LENGTH(1,1)` 和 `SSTOP`。已有数据集常用 300 m 全路段和 0.1 m 高程网格，车辆在前 50 m 进入工作状态，之后使用中间 200 m。

现有 Road100 数据中的这一纵向表被用于共同左右轮迹。LTPP 部分先生成左右轮迹的平均高程，再把该曲面输入 CarSim。因此其对应真值是实际输入曲面的高程和 IRI。将来使用独立左右轮迹时，需要同步保存两条轮迹与车辆行进位置，并重新定义评价标签。

### 目标速度

`speed_csv` 的两列为 `station_m,speed_ms`。文件采用 m/s，程序在写 CarSim 表时乘以 3.6，并显式设置 km/h。

```text
SPEED_TARGET_CONSTANT(1) 0
SPEED_TARGET_COMBINE(1) ADD
SET_UNITS SPEED_TARGET_S_TABLE(1) km/h ;
SPEED_TARGET_S_TABLE(1) LINEAR
 0.000000, 72.0000000
 300.000000, 72.0000000
ENDTABLE
```

该表交给 CarSim 驾驶员跟踪。车辆实际速度、纵向加速度和旅行时间应从输出读取。输入空间速度曲线时，其理想纵向加速度为 `a(s)=v(s)·dv(s)/ds`。以恒加速度分段积分时，可用 `v_next²=v_current²+2·a·Δs` 构造目标速度，但执行过程仍受驾驶员、动力系统和约束影响。

本项目此前出现过规划轨迹与 CarSim 回放存在差距的情况。检查时同时保存 `command_speed_ms`、实际 `speed_ms` 和 `ax_ms2`，并计算跟踪误差及实际旅行时间。

官方 `vs_run()` 负责完整运行，它的运行循环不更新外部程序的 Import/Export 数组。若后续要逐步输入油门、制动或外部控制量，应依据官方 API 建立逐步积分接口和对应模型配置。

## 4. 输出通道、单位和坐标

以下名称和单位来自现有成功运行的 `raw.vs` 元数据。新版本或新模板应再次核对该文件。示例程序会检查这些单位后再转换。

| 原生列名 | 元数据含义 | 原生单位 | 保存为 SI |
|---|---|---|---|
| `Time` | 时间 | s | `time_s` |
| `Station` | 车辆原点在路径上的纵向坐标 | m | `station_m` |
| `Vx` | 车辆瞬时质心纵向速度 | km/h | `speed_ms=Vx/3.6` |
| `Ax` | 车辆瞬时质心纵向加速度 | g | `ax_ms2=Ax×9.80665` |
| `Az` | 车辆瞬时质心垂向加速度 | g | `az_ms2=Az×9.80665` |

原生 `Az` 的元数据为 `Vert. accel., inst. CG, vehicle`。历史 GUI 文件还可能包含 `Az_SM` 等其他测点输出，使用时需要读取对应通道说明。

`Station` 的元数据为 `Station (path) at vehicle origin`。车辆原点、质心、前后轮接触点各有几何位置。若做相位敏感的路面反演，需利用轮轴几何或接触点输出检查配准。Road100 原流程按 `Station` 重采样，已有数据的独立轮接触相位认证仍有待补充。

示例保留原始振动幅值，输出转换仅执行单位换算。针对重力分量、坐标旋转或传感器方向的处理，应先确定具体通道定义和测量设置。

输出配置沿用此前跑通的组合。

```text
TSTEP 0.0005
IPRINT 2
OPT_VS_FILETYPE 4
OPT_ALL_WRITE 0
OPT_WRITE 1
OPT_DATAFMT 2
WRT_Time
WRT_Station
WRT_Vx
WRT_Ax
WRT_Az
```

积分步长为 0.5 ms，输出间隔为 `TSTEP×IPRINT=1 ms`，即 1000 Hz。这个输出频率与后续空间网格的 0.1 m 是两个独立设置。

## 5. 空间重采样与已有数据协议

原生输出先保留时间序列，再按实际 `Station` 插值到公共空间网格。下列代码需要额外安装 NumPy，仅在进行空间重采样时使用。

```python
import numpy as np

# station_m、az_ms2、speed_ms 来自 response_si.csv。
# 先核查时间严格递增、station单调且覆盖目标区间。
station_unique, indices = np.unique(station_m, return_index=True)
target_station = 50.0 + np.arange(2000) * 0.1
assert station_unique[0] <= target_station[0]
assert station_unique[-1] >= target_station[-1]
az_spatial = np.interp(target_station, station_unique, az_ms2[indices])
speed_spatial = np.interp(target_station, station_unique, speed_ms[indices])
```

已有 Road100 的 200 m 输入覆盖物理位置 50.0～249.9 m，形状为每次通行 2000 点。最近的 100 m IRI 实验进一步取这段数组的 `[500:1500]`，对应物理位置 100.0～199.9 m，每条父道路只保留一个 100 m 样本。

这批数据的原生输出间隔为 1 ms，已有流程使用线性空间插值。若换成更低采样率的响应，需要检查空间采样能力和混叠，再决定重采样策略。相同车辆跨道路的身份应由稳定的 vehicle ID 及模板哈希确定。

建议每次通行同时保存 `road_id`、`vehicle_id`、`platform_id`、`variant_id`、`traversal_id`、道路/模板/速度曲线哈希、DLL 版本、求解器设置及最终状态。这些字段便于复现同车跨路和同路跨车的配对关系。

## 6. 批量调用与排错

先用单 worker 跑通当前示例，再按许可与资源条件逐步增加进程。现有 Road100 曾使用 8 个 worker，该值反映当时机器的设置。新电脑的并发能力需要实测。

每个任务使用独立目录和输出文件，DLL 放在独立进程中调用。Windows 多进程入口需要 `if __name__ == '__main__':`。示例已经实现单任务的进程隔离、超时记录和输出校验，可在此基础上添加队列。

| 现象 | 检查与处理 |
|---|---|
| 提示需要 running copy of CarSim Browser / License Manager | 启动相应程序并确认 solver 许可，随后重新运行单案例 |
| DLL 加载失败或 WinError 193 | 核对 DLL 路径、64 位 Python、安装版本和运行库依赖 |
| GUI 案例成功而脚本失败 | 检查 `.sim` 的 INPUT、DATADIR、DLLFILE 及模板版本，再读 `native_status.json` 和 `run.log` |
| 模板缺关键字或外部文件 | 从当前版本有效 GUI 案例的完整 echo 文件生成模板，检查所有外部引用路径 |
| 有 CSV 但路程不足 | 检查终止条件、实际速度及日志中的中止原因。示例会判定覆盖失败 |
| 速度或加速度量级异常 | 查看 `raw.vs` 的单位，核对 km/h→m/s 和 g→m/s² |
| 只有响应列 `Az_SM` 等 | 确认所需测点，检查输出关键字。当前示例指定 `WRT_Az` |
| 拟合的速度、旅行时间或加速度与回放不一致 | 比较目标速度与实际速度，检查驾驶员跟踪、动力限值及终端状态 |
| 原生进程长时间无输出 | 检查许可窗口、日志和当前进程。示例的墙钟超时会结束对应子进程并记录 TIMEOUT |

求解器可能产生插值表范围警告。应根据具体字段、时刻及输出检查判断其影响，保存日志以便追查。
