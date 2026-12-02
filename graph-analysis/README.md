# 迭代三：训练期知识图谱与图分析

复用已登记清洗版本 `clean-agent-20260929-124232-bfc440f2` 和 `artifacts/iteration2/<版本>`。SQLite 保存实体、关系、来源、截止时间与版本，无需另装图数据库。数据和生成产物仍在 Git 忽略目录内，不随源码提交。

## 运行

在项目根目录使用 Python 3.9+，安装 `graph-analysis/requirements.txt`。Windows 使用 `.venv-ml/Scripts/python.exe`，Ubuntu 使用 `.venv-ml/bin/python`：

```powershell
.venv-ml/Scripts/python.exe graph-analysis/graph.py build
.venv-ml/Scripts/python.exe graph-analysis/graph.py status
.venv-ml/Scripts/python.exe graph-analysis/evaluate.py
.venv-ml/Scripts/python.exe graph-analysis/tasks.py content --input '{"userId":31}'
.venv-ml/Scripts/python.exe -m unittest discover -s graph-analysis -p 'test_*.py'
```

Ubuntu 将命令中的解释器替换为 `.venv-ml/bin/python`。构图先核对清洗文件哈希、时间边界、上游成功状态及画像覆盖，完成后原子发布版本数据库。已有完整版本可重复使用。数据库不完整时返回明确失败，不自动重新生成数据。

## 算法与接口

Agent 工具为 `graph_build`、`graph_status` 及六个独立算法工具：

| 工具 | 定义与选择依据 |
| --- | --- |
| `graph_content` | 电影类型多热向量归一化，用户训练期评分超过3的部分作权重，内容匹配作为可解释基线 |
| `graph_item_cf` | 训练期评分至少4分的用户电影矩阵，电影列余弦相似度，历史高分加权求和 |
| `graph_modularity` | Louvain 模块度最大化，随机种子42，自适应发现电影社区 |
| `graph_similarity_kmeans` | 同一电影投影邻接行归一化后 K-Means，默认8组、n_init=10、随机种子42 |
| `graph_pagerank` | 同一投影上的随机游走稳态概率，阻尼0.85，L1容差1e-10，上限200次 |
| `graph_topic_pagerank` | 同一 PageRank 方程，以类型、目标电影或用户高分历史构造个性化重启分布 |

课程提供的两份PDF未覆盖三类算法，选型依据为第三轮需求列出的算法方向。

算法输入为 `dataVersion`、可选 `userId/movieId/topic/count/clusters/exclude`；推荐必须指定用户，主题排名必须提供主题、电影或用户。默认同任务两种算法对照。图谱读取失败时禁止运行；不自动构图。推荐排除训练期已评分电影，返回不足时报告实际返回数。

图投影：高分训练关系的电影余弦相似度，每个电影最多保留前20条正相似邻边，再按最大权重对称化。两种社区算法和两种排名算法使用相同投影。孤立节点单独列出。每条原始/派生关系记录来源和版本，画像包含第二轮群体标签及PCA/NMF坐标。推荐证据附历史电影、评分及关系强度；实体标题、类型与用户属性可在SQLite中核验。

## 评价和局限

`evaluate.py` 只把验证/测试评分作为标签，绝不回写图谱。固定两种推荐公式后，在每个划分按ID选前100名合格用户，计算宏平均 Precision@10、Recall@10、NDCG@10。候选为全部图谱电影减训练期已评分电影，正例为对应划分评分至少4分的未见电影。该子集评价不代表全部用户或在线效果。

社区评价报告加权模块度、社区数量、孤立节点及密度。链接分析报告迭代次数、收敛残差，分数只表示网络重要性，不能当成质量或用户偏好。资源指标为含图投影构建的墙钟秒数及CSR投影字节数，不是整个进程峰值内存。用户属性未经核验；无训练历史或无高分历史会明确失败。

页面在“知识图谱与推荐”选项展示状态、六种算法、参数、双算法对照和代表性子图，并保留完整JSON及现有追问入口。`GET /api/graph/status` 可直接检查状态。Windows开发无需HDFS；沿用现有后端的最终Ubuntu/LLM联调另行执行，不能将本地算法验证表述为端到端验收成功。
