# 交给 Codex 的任务

复制以下文字到新电脑的 Codex。工作目录选为这个仓库。

> 请阅读 README.md 和 docs/tutorial.md，帮我在这台电脑完成一次 CarSim Python 原生 DLL 调用。
>
> 先检查 CarSim 版本、carsim_64.dll 路径、数据库目录和 64 位 Python。从 config.example.json 创建 config.json，填写实际安装路径。
>
> 确认 CarSim Browser 或 License Manager 能提供 solver 许可。需要我操作许可界面时，请指出具体步骤。
>
> 检查附带 P3 模板与本机版本是否兼容，运行 python run_carsim.py --prepare-only 并检查生成的 input.par 与 run.sim，然后运行 python run_carsim.py。
>
> 本次运行300 m平路和20 m/s目标速度。读取 native_status.json、run.log、raw.vs、response_si.csv 和 validation.json，检查返回码、路程覆盖、1 ms输出间隔与SI单位换算。
>
> 完成后汇报安装路径、solver版本、运行是否通过、墙钟耗时、终止路程、速度跟踪误差和输出绝对路径。保留生成的输入和日志供后续复现。
