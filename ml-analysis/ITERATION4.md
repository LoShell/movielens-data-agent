# 迭代四开发与运行

选择降维与聚类，验收依据见 `reports/iteration4/requirements-checklist.md`。

## 已有实现

`iteration4.py` 从已校验清洗数据重建本次画像和全局划分，提供 `pca` 与 `kmeans` 单类型命令。完整测试记录与抽查记录分别保存。旧的平滑画像不用于本轮分析。

`iteration4_harness.py` 提供独立实验 Harness，尚未接入旧 Web 界面。标准模式使用模型原生 function calling，完整单类报告回传模型。PTC 模式由模型通过 `run_typescript` 生成程序，调用同一业务工具并仅打印摘要。批量任务必须依规定顺序执行十次单类分析。

每次运行写入独立的新目录，保存 API 请求/响应、完整消息、模型生成程序、业务报告、usage、调用计数与源码哈希。API Key 不写入请求日志。usage 缺失时标记失败，禁止用估算值替代。正式实验前需确认当前模型支持原生工具调用。

PTC 当前在本机 Node.js 下运行，属于可信本地实验执行器，未提供不可信代码沙箱。不要将其开放为公共服务。程序子进程不会继承名称中包含 KEY 或 TOKEN 的环境变量。

## 数据口径

T1 沿用此前项目的 2002-01-01 UTC。高分定义为评分 >= 4，画像为各类型高分次数除以所有类型高分次数总和，多类型分别计数。全局用户按编号排序后使用 NumPy RandomState(42) 排列，截点为 floor(.64N)、floor(.80N)，分组后按编号排序供拟合与抽查使用。上述口径在报告中需明确记录。

## Windows 运行

在项目根目录执行。

```powershell
.venv-ml/Scripts/python.exe ml-analysis/iteration4.py prepare
.venv-ml/Scripts/python.exe -m unittest discover -s ml-analysis -p test_iteration4.py
.venv-ml/Scripts/python.exe ml-analysis/iteration4.py pca --genre Action --output artifacts/iteration4/manual-pca
```

配置本机环境变量 `LLM_API_KEY`、`LLM_MODEL`、`LLM_BASE_URL` 后，执行真实 API 实验。模型名须经账号实际验证，不依赖项目中的默认值。

```powershell
.venv-ml/Scripts/python.exe ml-analysis/iteration4_harness.py --kind pca --mode standard --output artifacts/iteration4/E1
.venv-ml/Scripts/python.exe ml-analysis/iteration4_harness.py --kind pca --mode ptc --output artifacts/iteration4/E2
.venv-ml/Scripts/python.exe ml-analysis/iteration4_harness.py --kind pca --mode standard --batch --output artifacts/iteration4/E3
.venv-ml/Scripts/python.exe ml-analysis/iteration4_harness.py --kind pca --mode ptc --batch --output artifacts/iteration4/E4
.venv-ml/Scripts/python.exe ml-analysis/iteration4_harness.py --kind kmeans --mode standard --output artifacts/iteration4/E5
.venv-ml/Scripts/python.exe ml-analysis/iteration4_harness.py --kind kmeans --mode ptc --output artifacts/iteration4/E6
.venv-ml/Scripts/python.exe ml-analysis/iteration4_harness.py --kind kmeans --mode standard --batch --output artifacts/iteration4/E7
.venv-ml/Scripts/python.exe ml-analysis/iteration4_harness.py --kind kmeans --mode ptc --batch --output artifacts/iteration4/E8
```

四个用户 Prompt 由同一个函数生成，不随模式变化。两种模式的系统提示与工具接口因机制而异，完整保存在轨迹中，产生的额外开销纳入总 Token。

## Git Bash 正式实验

在已配置 API 环境变量的 Git Bash 窗口中运行下面命令。准备好的画像和划分沿用本地文件。

```bash
cd /d/MYfile/3-1/BDA/LAB/movielens-data-agent
export PYTHONIOENCODING=utf-8
export PYTHONUTF8=1
task_experiment_root="artifacts/iteration4/formal-$(date +%Y%m%d-%H%M%S)"
printf '实验目录：%s\n' "$task_experiment_root"
./.venv-ml/Scripts/python.exe ml-analysis/iteration4_suite.py run --output "$task_experiment_root"
```

该脚本依次启动 E1 到 E8，每轮均建立独立会话，逐项检查 API 用量、调用次数、PTC 摘要指标、完整业务报告和核查明细。出现异常时终止并保留已有记录。成功后生成 `token-summary.csv` 与 `comparison.json`。其中 Token 统计使用 API 返回的累计输入/输出用量，含缓存命中和推理 Token 对应的实际接口统计。

后续可仅核对已保存的结果，无需重新调用 API：

```bash
./.venv-ml/Scripts/python.exe ml-analysis/iteration4_suite.py verify --output "$task_experiment_root"
```

## 已完成真实接口预检（2026-12-22）

DeepSeek `deepseek-v4-flash` 在本机成功完成 Action PCA 标准模式与 PTC 调试。标准模式记录 `api-check-fixed-20261222-144001/standard`，总 Token 7585；最终 PTC 摘要预检 `ptc-summary-check-20261222-144543`，总 Token 5121。两者都是两次模型请求和一次业务计算，完整报告相同，PTC 摘要包含准确验证与测试指标。预检期间修改了 Harness，记录仅用于验证流程，正式对照以同一版本运行的 E1–E8 为准。

## 尚待完成

- 八组真实实验及逐项结果一致性检查。
- Token 对比图、执行截图和最终 PDF，需组号、署名及截止日期。
- 旧 Web 界面接入按实际演示需要决定，作业正文未要求必须通过原 Web 界面完成。

本地业务预运行和人工编写的 TypeScript 冒烟测试仅用于正确性验证，不计入正式八组实验，不产生真实 API Token 结论。
