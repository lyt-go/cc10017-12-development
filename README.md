# 岩土工程勘察数据管理系统

岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  通用模块工作台
│   ├── src/views/ParameterStatView.vue 参数统计取证复核工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 项目登记 | `project_register` | 勘察项目 | 项目编号、项目名称、工程地点 |
| 钻孔记录 | `borehole_record` | 钻孔档案 | 钻孔编号、所属项目、钻孔深度 |
| 地层划分 | `stratum_layer` | 地层记录 | 所属钻孔、层序编号、层底深度 |
| 土样采集 | `soil_sample` | 土样档案 | 样品编号、取样钻孔、取样深度 |
| 室内试验 | `lab_test` | 试验记录 | 试验编号、样品编号、试验项目 |
| 原位测试 | `in_situ_test` | 测试记录 | 测试编号、测试钻孔、测试类型 |
| 岩样鉴定 | `rock_sample` | 岩样档案 | 岩样编号、取样钻孔、岩石名称 |
| 水文观测 | `groundwater_obs` | 水文记录 | 钻孔编号、初见水位、稳定水位 |
| 钻探日志 | `drilling_log` | 钻探记录 | 钻孔编号、钻进回次、进尺深度 |
| 测绘布点 | `survey_point` | 测点档案 | 测点编号、所属项目、坐标X |
| 剖面图编绘 | `profile_section` | 剖面资料 | 剖面编号、所属项目、剖面起点 |
| 承载力分析 | `bearing_capacity` | 分析结果 | 分析对象、持力层深度、承载力特征值 |
| 物探测试 | `seismic_survey` | 物探数据 | 测线编号、测试方法、测线长度 |
| 参数统计 | `parameter_stat` | 统计成果 | 统计范围、参数名称、样本数量 |
| 勘察报告 | `survey_report` | 报告编制 | 报告编号、所属项目、报告章节 |
| 质量审查 | `quality_check` | 审查记录 | 审查对象、审查类型、审查标准 |
| 仪器标定 | `equipment_calib` | 标定记录 | 仪器名称、仪器编号、标定日期 |
| 数据归档 | `data_archive` | 归档档案 | 归档对象、归档类型、数据量 |

## 参数统计复核取证

参数统计需要用同孔原位测试相互校核。除 18 个业务模块外，复核过程另有两类单据，
它们不计入模块数量，存放在 `store.documents()`：

- **对照取证单** `comparison_evidence`：按测试类型和深度列出同孔可比测次，
  区分「可比」「仅解释（异常标记）」「拒绝：跳级 / 超出容许误差」，
  并单独标出补报后命中容许误差、但测试员原组合未选用的新测次；
- **统计回执** `stat_receipt`：复核通过后返回实际入样测次，可逐笔查询原位测试。

规则：

- 对照组合的两条记录必须属于同工程、同一钻孔、同一试验类型；
- 补报第三测次也命中容许误差时，原组合不能直接沿用，取证单会给出
  `verdict = 不能直接沿用原组合，需退回核对新测次`；
- 带异常标记的测次只能解释争议，跳级测次作为已确认的计数记录须拒绝；
- 已发布统计按实际采用的参考深度和原始测次核对，不接受新一轮测次替换历史依据；
- 复核请求必须关联对照取证单，样本数量按真正采用的测次重新核定，
  同一测次在一轮样本量中只计一次。

接口（必须先于通用 `/{module}` 路由注册，见 `app/routers/__init__.py`）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/in_situ_test/comparables?borehole=&test_type=&depth=&tolerance=` | 按测试类型和深度查找同孔可比测次 |
| POST | `/api/parameter_stat/comparison_evidence` | 生成对照取证单，`values` 含 `borehole`、`test_type`、`reference_depth`、`selected_occurrence_ids`（两条）、可选 `statistic_id` |
| GET | `/api/parameter_stat/comparison_evidence/{id}` | 取证单详情 |
| POST | `/api/parameter_stat/{id}/actions` | `action=复核通过` 时附带 `evidence_id`、`adopted_occurrence_ids`、可选 `reference_depth` |
| GET | `/api/parameter_stat/{id}/receipt` | 该统计成果的复核回执 |
| GET | `/api/in_situ_test/{id}` | 逐笔查询原位测试 |

示例数据里 ZK-A1 12m 附近已有 WS-A1-03（11.98）、WS-A1-04（12.02）、
补报 WS-A1-05（12.00）、异常标记 WS-A1-06（11.99）和跳级 WS-A1-07（12.60）；
统计成果 4 是已发布统计，冻结参考深度 12.00m、采用测次 4、5。

## 约定

- 全部模块共享前端工作台和一套资源路由。各模块的业务规则位于 `backend/app/services/`。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
