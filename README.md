# AST 与 Z3 驱动的 Python 状态机差分测试

本地命令行工具。测试同步、单层状态机及无副作用的整数条件。主库为 python-statemachine，对照库为 transitions。没有网络测试和自动提交功能。

## 主要结果

普通组的 100 张图各执行两条 64 步序列。随机策略命中 996/1371 条可达分支，Z3 引导策略命中 1371/1371 条，均未出现三方差异。两者步数相同，耗时不同。

另一组在初态复用同一个正向与否决回调。60 条序列中有 55 条出现同类差异，其中 22 条触发了自环。仅比较状态值会漏掉这些自环。独立复现见 [shared_guard.py](examples/shared_guard.py)，上游反馈见 [python-statemachine #739](https://github.com/fgmacedo/python-statemachine/issues/739)。这 55 条记录对应一个问题。

## 单人项目交接

使用完整交接包时，先阅读[开始使用](开始使用.txt)。解压后可直接打开 `状态机差分回放.html`，也可在 Windows x64、64 位 CPython 3.11 环境双击 `check.cmd` 做离线核验。文件清单、离线依赖、完整记录和网页随 ZIP 提供。仅检出源码时请使用下面的命令。

## 在当前电脑运行

在此目录打开 PowerShell，使用已安装好依赖的项目虚拟环境。新环境可用 Python 3.11 执行 `python -m venv .venv` 后运行 `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`。

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m pytest -q
& $python -m fsm_diff replay examples/review.json
& $python -m fsm_diff replay evidence/shared/reduced-z3.json
& $python examples/shared_guard.py
```

前两个命令检查自动化测试和普通样例。后两个命令用于复现已观察到的差异，在当前固定版本上预期分别返回退出码 1 和断言失败。pytest 中对应的独立上游行为测试标为严格 xfail，上游修复后会提示 XPASS，需重新核对。

## 生成、回放和核验

```powershell
& $python -m fsm_diff run --start 101 --graphs 100 --steps 64 --bound 8 --out runs/new-baseline
& $python -m fsm_diff run --start 101 --graphs 30 --steps 64 --bound 8 --shared --out runs/new-shared
& $python -m fsm_diff verify runs/new-baseline --regenerate
& $python -m fsm_diff verify runs/new-shared --regenerate
& $python -m fsm_diff replay runs/new-shared/101-z3.json --trace runs/decision.log
& $python -m fsm_diff shrink runs/new-shared/101-z3.json --out runs/small.json
& $python -m coverage run -m pytest -q
& $python -m coverage report
```

- 输出文件和目录必须使用新路径，防止覆盖旧实验。`run` 和 `replay` 返回 0 表示三方一致，1 表示有差异。每条序列在首次差异处结束。完整输入、已执行的逐步结果和软件版本保存在 JSON 中。
- `verify` 需要完整批次目录。它会比对 `settings.json` 和 `summary.json`，逐条回放原始序列及缩减样例，穷举整数对核对可达分支，并检查计数和耗时加总。核验通过表示本次回放与记录一致，允许复现已记录的差异。穷举支持上界 0 至 32。
- 加入 `--regenerate` 会逐条比对按种子生成的状态图和全部输入，包括首个差异之后尚未执行的后续步骤。它不会改写已有文件。
- `--shared` 专门让初态的一条规则复用同一个正反条件。该组用于复核已知现象，应独立于普通组统计。重复命中不代表多个问题。
- `shrink` 尝试删减事件、规则、无用状态及简化参数，同时保留差异涉及的库、字段、事件与启用方向。得到的样例不保证全局最小。
- `--trace` 用 PySnooper 记录本地参考模型的判断，可含本机路径，仅留作本地调试。

## 输入与判定

[普通样例](examples/review.json) 使用状态编号 0、1、2，初态固定为 0。规则按数组顺序从零编号。每步给出事件名和两个整数 `x`、`y`。表达式支持整数、负号、加减、比较、链式比较、布尔常量及 `and/or/not`。不执行输入代码。

- `guard` 为正向条件，`unless: true` 表示取反。正向条件可以附带 `veto`，此时只有正向为真且否决条件为假才通过。两者文本相同时，适配器复用同一回调。
- 参考模型按声明顺序选中第一条满足条件的规则。Z3 对第 i 条边求解“当前条件成立且前面所有同源同事件条件均不成立”，另外构造多条同时成立、全部拒绝及被否决的输入。
- 两个适配器分别调用各自的查询和执行接口，用回调记录实际触发的分支。这样可以区分自环和未触发。分支序号、目标状态和是否可执行逐项比较。
- 两套库共享整数表达式求值器，库负责选择分支。独立的 Z3 翻译与穷举测试用于校验求值器。范围不含异步、嵌套状态、持久数据及有副作用的条件。

## 文件与指标

- [开发清单](PLAN.md)记录验收范围。完整交接包与源码仓库的区别见[开始使用](开始使用.txt)。
- [普通组汇总](evidence/baseline/summary.json)和[同名条件组汇总](evidence/shared/summary.json)保存版本、种子范围和计数。`evidence` 只收录汇总及精选样例，单个样例可用 `replay` 查看。原始批次在本机 `runs/baseline` 和 `runs/shared`，不纳入 Git。可分别运行 `& $python -m fsm_diff verify runs/baseline` 和 `& $python -m fsm_diff verify runs/shared` 复核。新检出的仓库可按上述命令重新生成完整批次。
- 两种策略使用相同的图和事件步数上限。随机策略均匀选择事件及整数，Z3 策略沿可行路径访问目标后以随机事件补足预算。运行耗时包含生成和执行，Z3 一侧另计入求解时间。未按相同耗时做比较。
- `covered/feasible` 表示各图中三方一致实际命中的不同分支数之和，除以该整数域内从初态可达的分支数之和。它不同于 coverage.py 统计的本工具源码覆盖率。

## 重新生成回放页

若已有完整的 `runs/baseline` 和 `runs/shared`，运行 `& $python -m fsm_diff demo --runs runs --out runs/player.html`。工具会先核验两个目录，再将数据嵌入单文件网页。若重跑实验，可将两次 `run` 的输出分别命名为 `runs/repeat/baseline` 与 `runs/repeat/shared`，再把 `--runs` 参数改为 `runs/repeat`。

开发者可在已提交的本地 Git 仓库中执行 `& $python -m tools.build_handoff --wheels .venv/wheels --out runs/handoff.zip` 重新打包。该命令需要已核验的两组原始数据及完整的 Windows x64、Python 3.11 依赖缓存。原始数据及其耗时摘要应与已提交的证据匹配。

## 复算统计与许可

对已核验的两个完整批次执行 `& $python -m tools.report_metrics runs`，可按事件步数复算累计分支数、首次差异位置及仅检查状态会漏掉的记录。重做实验时，将两个输出目录分别命名为 `runs/repeat/baseline` 和 `runs/repeat/shared`，把参数换成 `runs/repeat`。

项目原创代码使用 [MIT 许可证](LICENSE)。第三方库适用各自的许可，Z3 的许可说明见 [tools/Z3-NOTICE.txt](tools/Z3-NOTICE.txt)。
