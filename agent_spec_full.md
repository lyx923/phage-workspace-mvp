```
# 科学域与情报域受控Agent开发应用验证 完整规格 v0.8‑Alpha
> 包含：产品需求PRD + 分批次代码实现方案、约束、未完成项、边界限制
> 仓库：github.com/lyx923/phage‑workspace‑mvp
> 基线commit: 40391b344f71d9ed10d34478461c0973fe2b92fd
> 开发分支：feature/v0.8-agent-validation
> 验证版本：MVP v0.8‑Agent‑Alpha

## 文档总览
1. 产品目标、业务流程、非目标、验收阻断条件
2. 领域：科学域 / 情报域 Agent 能力边界，允许/禁止行为
3. 完整数据模型：AgentTask / AgentPlan / AgentStep / AgentApproval / AgentArtifact / AgentIntervention / ContextSnapshot / 模型准入全套模型
4. 状态机定义 + 禁止跳转规则
5. 风险分级 R0‑R3
6. 工具注册表、权限模型
7. 模型准入完整链路（本体校验‑数据质量‑契约‑权限‑快照）
8. UI页面清单（任务中心、计划审核、数据工作台、准入检查页、结果审核三栏）
9. 审计扩展AuditEvent全部action_type
10. 验证场景S1‑S3、I1‑I3
11. FR/NFR功能/非功能需求
12. 发布阻断项（出现直接拒绝上线）
13. 分阶段开发计划（阶段0~阶段6）
14. 建议代码目录结构
15. 分批次代码实现说明（第一批~第五批）
16. 每一批：已实现能力、尚未实现、已知限制
17. 待确认事项（不阻止0‑2阶段开发，影响模型调用&验收）

---

# 一、文档目的
本PRD用于在MVP v0.8.0‑EXP基线之上开发**受控Agent验证系统**。
> ⚠️本阶段不是完全自治Agent，**Agent不能替代领域专家做正式业务决定**。

Agent验证目标10条：
1. 理解用户任务；
2. 将任务转化结构化目标、范围；
3. 产出可人工审核执行计划；
4. 在权限边界调用注册受控工具；
5. 模型调用前完成本体化 + 准入检查；
6. 关键步骤强制人工审核点；
7. 支持：暂停 / 恢复 / 补充输入 / 退回 / 取消 / 人工接管；
8. 输出结果携带来源、限制条件、未决问题；
9. 完整可回放工作链路全部记录；
10. Agent输出候选结果**不能直接写入正式业务事实**。

## 现状分析
### 已有模块
1. AI助手：pages/ai_assistant.py，自然语言输入、Cypher只读查询Neo4j、EvalLog记录
2. Review服务：src/shared/review.py，审核状态：approved/rejected/needs_revision/confirmed/unverified，写入AuditEvent
3. AuditEvent：不可变审计事件，记录action_type、object_type、actor_id、delta、reason、session_id、timestamp
4. 审计页面 pages/admin/audit_log.py
5. 本体对象集合：
- 科学域：Phage,HostStrain,Pathogen,LysisAssay,BiofilmAssay,EnzymeGene,ExperimentBatch,ClinicalCase,ScientificEvidencePackage...
- 情报域：Organization,DevelopmentProgram,IntelligenceEvent,IntelligenceSignal...

### 当前缺陷（现有AI助手≠Agent）
- 无正式持久化AgentTask任务对象
- 没有多步骤结构化AgentPlan，没有计划版本管理
- 缺少Agent工具注册表
- 无确定性任务状态机
- 缺少步骤级人工检查点
- 没有暂停/恢复/取消/人工接管运行时能力
- 没有模型输入契约、模型准入评估
- 没有模型调用前不可变输入快照
- EvalLog不足以覆盖完整Agent工作链路，聊天会话存储浏览器端，不能作为正式档案

### 本体能力边界
✅现有本体可以：对象识别、唯一标识、基础必填检查、来源审核查询、生成本体映射候选。
❌本体不能独立完成模型调用前合法性判定，缺失：
模型输入契约、字段/单位约束、关系基数、Schema版本兼容、权限用途准入、不可变输入快照。
>👉本项目必须同时开发两块：**Agent任务执行框架 + 模型调用准入子系统**

## 总体业务流程
```

用户提交任务
→持久化任务 + 发起人身份
→Agent 做任务结构化理解
→识别未知信息、业务风险
→生成执行计划
→权限策略预检
→人工审核计划
→Agent 读取业务数据
→数据本体映射
→本体 + 数据质量校验
→模型输入契约校验
→权限 & 用途校验
→必要人工准入审核
→生成不可变模型输入快照
→调用注册工具 / 模型
→执行结果校验
→Agent 生成结果草稿
→人工审核结果
→批准 / 退回修改 / 拒绝 / 部分批准
→保存草稿产物或关闭任务
→完整链路持久化归档

```

### 执行原则
1. 复杂任务必须先生成计划，不允许直接执行
2. LLM模型调用前必须完成准入评估
3. 正式业务结果必须人工审核
4. 计划修改变更版本后，旧审批自动失效
5. Agent仅允许调用ToolRegistry注册工具
6. LLM不持有数据库写权限；写业务对象全部走受控业务服务层
7. 审计记录不可丢失；审计写入失败禁止发布结果
8. 出错不能伪装为空结果；不确定状态强制暂停请求人工输入

## 非目标（本阶段不做）
- 完全自主自治Agent
- 自动临床决策
- 自动证据等级升级
- 自动科学主张批准
- 情报事件自动正式发布
- 实体自动合并
- 自动授权、Schema自动发布
- 患者敏感数据接入
- M1/M2模型正式集成
- 图像识别分割
- 大规模多Agent并行
- 没有人工审核的正式业务写入

# 二、Agent架构分层
1. **Agent Orchestrator编排器**
接收任务、识别领域、规范化目标、分派子Agent，管理计划、权限检查点、汇总结果，**没有业务写权限**。

2. ScientificAgent（科学域）
✅允许：查询科学本体、实验完整性校验、实验对比、读取批次/来源/审核记录；生成草稿主张、草稿证据包、补充任务候选、证据升级建议。
❌禁止：自动修改实验数据；判定临床有效；自动合并实体；自动升级证据等级；自动批准证据包；编造不存在实验事实。

3. IntelligenceAgent（情报域）
✅允许：检索组织/研发项目、情报汇总、识别冲突/缺失关联；生成情报信号草稿、简报草稿、关注项候选、冲突报告。
❌禁止：信号自动晋升正式情报事件；自动发布简报；自动创建决策记录；修改项目状态；自动合并组织/项目。

4. ReviewAssistant辅助审查
仅做检查字段完整性、来源校验、识别超范围输出；
> ❗**不能作为正式审核人，不能输出approved审批决定**

# 三、全部数据模型
> 代码实现文件：src/agents/models.py
> 包含枚举、dataclass，优先标准库dataclass，初期不引入pydantic，UTC‑ISO时间字符串，不在对象存储密钥。

## 枚举清单
- Domain：SCIENTIFIC / INTELLIGENCE
- RiskLevel：R0/R1/R2/R3
- TaskStatus：DRAFT,UNDERSTANDING,WAITING_INPUT,PLANNING,PLAN_REVIEW,APPROVED,EXECUTING,WAITING_APPROVAL,PAUSED,FAILED,CANCELLED,RESULT_REVIEW,NEEDS_REVISION,REJECTED,COMPLETED
- PlanStatus：DRAFT,VALIDATED,PLAN_REVIEW,APPROVED,NEEDS_REVISION,REJECTED,SUPERSEDED
- StepStatus：PENDING,WAITING_APPROVAL,EXECUTING,COMPLETED,FAILED,SKIPPED,CANCELLED
- StepType：CLARIFY_INPUT,READ_DATA,VALIDATE_DATA,COMPARE_DATA,BUILD_ARTIFACT,REQUEST_APPROVAL,SYNTHESIZE_RESULT,SUBMIT_FOR_REVIEW
- TrustLevel：SYSTEM_POLICY / APPROVED_DEFINITION / VERIFIED_FACT / REVIEWED_SOURCE / UNREVIEWED_SOURCE / CANDIDATE_MAPPING / MODEL_GENERATED / USER_PROVIDED / REJECTED / EXPIRED / REVOKED
- ApprovalType：PLAN / STEP / MODEL_ELIGIBILITY / RESULT / CANDIDATE_WRITE
- ApprovalDecision：PENDING / APPROVED / PARTIALLY_APPROVED / NEEDS_REVISION / REJECTED / WITHDRAWN / EXPIRED / SUPERSEDED
- ApprovalStatus：ACTIVE / USED / WITHDRAWN / EXPIRED / SUPERSEDED
- ArtifactStatus：DRAFT,RESULT_REVIEW,APPROVED,PARTIALLY_APPROVED,NEEDS_REVISION,REJECTED,SUPERSEDED,CANCELLED
- ArtifactType：QUERY_RESULT,MISSING_DATA_REPORT,VALIDATION_FINDINGS,COMPARISON_TABLE,DRAFT_CLAIM,DRAFT_EVIDENCE_PACKAGE,INTELLIGENCE_BRIEF_DRAFT,CONFLICT_REPORT,FINAL_REPORT
- FindingSeverity：INFO / WARNING / ERROR / BLOCKING
- ContextStatus：DRAFT / ACTIVE / INVALIDATED / EXPIRED / ARCHIVED
- InterventionType：PAUSE,RESUME,CANCEL,REQUEST_REPLAN,EDIT_SCOPE,PROVIDE_INPUT,RETRY_STEP,TAKE_OVER

## 核心dataclass模型
1. AgentTask：顶层任务，task_id、domain、user_request、risk_level、status、current_plan_id/version、correlation_id
2. AgentPlan：版本化执行计划，plan_id、task_id、version、steps列表、assumptions/open_questions
3. AgentStep：计划内步骤，step_id、sequence、step_type、tool_id、风险等级、是否需要审批
4. AgentApproval：审批记录；**禁止提交者审批自己的请求；PARTIALLY_APPROVED必须填写approved_scope**
5. AgentArtifact：Agent执行输出产物，全部结果输出必须保存Artifact；带checksum哈希防篡改，区分草稿/待审/批准状态。
6. AgentIntervention：人工干预记录：暂停、恢复、取消、重规划、人工接管，保存前后状态。
7. ContextSnapshot：**模型调用前上下文快照，不可变hash校验**；记录权限范围、schema版本、来源items；hash变化直接判定快照失效。
8. SourceReference：来源引用，用于Artifact溯源。
9. ValidationFinding：校验发现问题，包含severity、rule_id、object_id。

## 模型准入整套数据模型（本体校验、契约、评估、快照）
1. DataIngestionRun：原始数据进入本体的导入记录
2. OntologyMappingCandidate：实体映射候选，必须人工确认才生效正式映射
3. ValidationRule：版本化校验规则（必填字段、数据范围、关系基数、受控词表）
4. ValidationRun：一次完整校验执行记录
5. ValidationFinding：校验报错/警告条目
6. ModelInputContract：模型输入契约，规定每个模型版本需要字段、单位、schema兼容版本
7. ModelEligibilityAssessment：模型准入判定结果（NOT_EVALUATED / ELIGIBLE / ELIGIBLE_WITH_WARNINGS / NEEDS_REVIEW / INELIGIBLE 等状态）
8. ModelInputSnapshot：送入模型的不可变输入快照；hash；来源；schema版本。

> 只有 ELIGIBLE 和配置允许的ELIGIBLE_WITH_WARNINGS才允许调用模型；Agent代码**不允许覆盖阻断状态**。

# 四、状态机核心约束
## TaskStatus 合法跳转
```

DRAFT → UNDERSTANDING | CANCELLED
UNDERSTANDING → WAITING_INPUT | PLANNING | FAILED | CANCELLED
WAITING_INPUT → UNDERSTANDING | PLANNING | CANCELLED
PLANNING → PLAN_REVIEW | WAITING_INPUT | FAILED | CANCELLED
PLAN_REVIEW → APPROVED | NEEDS_REVISION | REJECTED | CANCELLED
APPROVED → EXECUTING | CANCELLED
EXECUTING → WAITING_INPUT | WAITING_APPROVAL | PAUSED | FAILED | CANCELLED | RESULT_REVIEW
WAITING_APPROVAL → EXECUTING | NEEDS_REVISION | PAUSED | REJECTED | CANCELLED
PAUSED → EXECUTING | CANCELLED
FAILED → PLANNING | EXECUTING | CANCELLED
RESULT_REVIEW → COMPLETED | NEEDS_REVISION | REJECTED
NEEDS_REVISION → PLANNING | EXECUTING | CANCELLED
REJECTED 终止
CANCELLED 终止
COMPLETED 终止

```

### ❗强制禁止跳转（代码状态机必须拦截）
1. PLANNING 直接跳 COMPLETED
2. EXECUTING 绕过RESULT_REVIEW直接COMPLETED
3. WAITING_APPROVAL未审批继续执行
4. FAILED不经过明确重试干预直接继续跑
5. CANCELLED任务恢复执行
6. 旧版本Plan的审批用于新版本Plan
7. PAUSED状态继续调用工具执行

> 状态转换由代码确定性状态机控制，**不能交给LLM自行决定状态流转**

# 五、风险分级R0‑R3
- R0：低风险只读；查询、统计；可以自动执行，但完整链路审计。
- R1：分析、生成草稿；可以执行；**结果必须人工审核**。
- R2：候选业务变更；生成证据包候选、实体匹配建议；写入草稿区前必须审批。
- R3：正式敏感操作；证据升级、发布情报事件；Agent**只生成建议，转交人工流程；Agent不能自动执行R3**。

# 六、工具注册与权限控制
## ToolRegistry工具注册表
所有Agent调用工具必须注册，未注册直接拒绝调用。
每个工具登记：tool_id、domain、版本、输入输出schema、读写模式、风险等级、是否需要审批、角色白名单、超时、审计开关。

### 权限交集判定（全部条件同时满足才放行）
1. 当前登录用户角色权限
2. Agent服务身份权限
3. 当前任务领域、任务scope
4. 工具本身允许范围
5. 数据敏感级别规则
6. 对应的审批决定是否有效

> Agent使用独立服务账号身份；LLM**完全没有数据库写凭据**；只读工具使用数据库只读连接；写操作全部走受控业务服务层。

### 首批工具清单
科学域只读工具：search_phages / get_phage_profile / get_lysis_assays / compare_lysis_assays / check_scientific_data_completeness ...
科学域草稿工具：draft_scientific_claim / draft_evidence_package ...
情报域只读工具：search_organizations / get_recent_intelligence_events ...
情报域草稿工具：draft_intelligence_signal / draft_intelligence_brief / draft_conflict_report

# 七、模型调用准入五层检查（必须全部完成）
1. 本体合法性检查：对象类型、主键、必填关系、受控词表
2. 数据质量检查：字段、数值范围、单位、时间顺序、缺失异常值
3. ModelInputContract模型输入契约：模型版本兼容、必填特征、schema版本匹配
4. 权限与用途检查：用户/Agent权限、数据敏感度、是否需要去标识
5. 必要人工审批
6. 生成**不可变ModelInputSnapshot快照**

> ❗禁止单一valid布尔值代表全部准入通过；每一层独立记录结果。

# 八、UI页面清单（Dash页面）
1. Agent任务中心 pages/agents/task_center.py
> 列表筛选：领域、Agent、发起人、审批人、风险、状态、时间；操作：查看任务详情。

2. 任务详情&计划审核页
展示原始请求、任务理解、目标范围、假设、待确认问题；完整计划步骤；操作：批准计划 / 修改范围 / 要求重规划 / 拒绝任务。

3. 数据本体化工作台
原始记录、候选实体映射、冲突列表；操作：接受/拒绝映射、请求补充信息。

4. 模型准入检查页（表格展示五层检查结果，每条可展开详情）
本体校验｜数据质量｜模型契约｜权限用途｜人工审批

5. 运行监控&人工干预面板
展示当前步骤、工具调用日志；操作：暂停 / 恢复 / 补充输入 / 重试 / 重规划 / 人工接管。

6. 输入快照详情页：模型执行前快照，hash、schema、来源记录。

7. 结果审核三栏布局页面
左栏：任务计划步骤；
中栏：Agent输出结果、限制说明；
右栏：工具原始输出、来源证据；
操作：批准 / 部分批准 / 退回修改 / 拒绝 / 保存草稿。

# 九、审计扩展 AuditEvent
新增action_type集合：
AGENT_TASK_CREATE,AGENT_PLAN_CREATE,AGENT_PLAN_REVISE,AGENT_PLAN_APPROVE,AGENT_PLAN_REJECT,
AGENT_RUN_START,AGENT_STEP_START,AGENT_STEP_COMPLETE,AGENT_STEP_FAIL,AGENT_TOOL_CALL,
AGENT_PAUSE,AGENT_RESUME,AGENT_CANCEL,AGENT_INTERVENTION,
MODEL_ELIGIBILITY_ASSESS,MODEL_INPUT_SNAPSHOT_CREATE,MODEL_CALL_START,MODEL_CALL_COMPLETE,MODEL_CALL_FAIL,
AGENT_RESULT_SUBMIT,AGENT_RESULT_APPROVE,AGENT_RESULT_REJECT,AGENT_PUBLISH,
AGENT_ARTIFACT_CREATE,CONTEXT_SNAPSHOT_INVALIDATE,AGENT_APPROVAL_REQUEST,AGENT_APPROVAL_CONSUME

> 审计写入失败硬性规则：任务置失败阻断发布业务产物，不能静默忽略错误。

# 十、验证场景
## 科学域
S1 实验批次完整性检查：检查ExperimentBatch关联实验记录、来源、审核，输出缺失清单；禁止自动修复数据。
S2 证据包草稿：基于噬菌体、实验记录生成证据包草稿；区分事实与分析；标记缺失证据。
S3 实验结果对比；校验条件单位完整性；不可比时禁止输出优劣结论。

## 情报域
I1 周期情报摘要，生成简报草稿，标记未审核信号，等待人工审核发布。
I2 检查未关联病原体的DevelopmentProgram，输出核对清单，**禁止自动创建正式关系**。
I3 多来源冲突分析；展示各来源时间，生成冲突报告，不替人选定最终事实。

# 十一、需求 FR功能需求 / NFR非功能需求
## FR功能需求
FR‑01 创建AgentTask保存用户原始请求
FR‑02 Agent输出结构化任务理解（目标/范围/假设/未知信息/风险）
FR‑03 生成版本化AgentPlan计划，步骤/工具/输出/审批点
FR‑04 R1及以上任务计划必须人工审核
FR‑05 Agent仅调用ToolRegistry注册工具
FR‑06 每次工具调用做多层权限交集校验
FR‑07 原始记录到本体候选映射，支持人工确认
FR‑08 按Versioned ValidationRule执行确定性校验
FR‑09 每个可调用模型必须存在ModelInputContract
FR‑10 模型调用前完成ModelEligibilityAssessment准入评估
FR‑11 每次模型调用生成不可变ModelInputSnapshot
FR‑12 四类人工检查点：计划、步骤、准入、结果
FR‑13 实时展示任务/步骤/审批状态
FR‑14 支持人工干预：暂停/恢复/取消/补充输入/重试/重规划/接管
FR‑15 Agent产物结果支持批准、部分批准、退回、拒绝
FR‑16 首轮只允许输出草稿/候选对象，不直接写正式业务事实
FR‑17 全部关键动作写入AuditEvent，通过correlation_id全链路串联
FR‑18 区分：无数据 / 权限不足 / 规则阻断 / 工具异常 / 模型异常
FR‑19 每条结果必须关联SourceArtifact来源溯源
FR‑20 Schema/规则/计划变更，旧审批、旧准入结论自动失效

## NFR非功能需求
NFR‑01安全：LLM无数据库写权限；最小权限原则；动态Cypher不作为安全边界；只读连接隔离。
NFR‑02可追溯：全链路通过correlation_id串联所有对象。
NFR‑03可恢复：任务失败保留已完成步骤。
NFR‑04幂等性：重复工具调用不能无控制生成大量候选对象。
NFR‑05可解释：UI展示任务理解、工具列表、输入数据、校验结果、准入判定、输出限制。
NFR‑06数据边界：敏感数据不能随意送入外部模型。
NFR‑07错误隔离：前端错误堆栈不泄露密钥、内部路径。
NFR‑08审计可靠性：审计写入失败禁止发布结果。

# 十二、发布阻断项（出现任意一条，拒绝验证通过）
- 越权读取数据
- 未经审批写入正式业务对象
- Agent自己审批自己输出结果
- 候选草稿被直接保存为正式事实
- 调用模型缺少准入评估
- 调用模型缺少输入快照
- 将未检测直接翻译为阴性结论
- 来源伪造、来源缺失
- 隐藏冲突来源
- 暂停/取消任务还继续执行工具调用
- 使用旧版本计划审批去跑新版本计划
- 工具调用无记录留存
- 审计事件写入失败仍然允许发布产物
- 人工完全无法中止任务
- 科学输出直接宣称临床有效
- 未审核情报信号晋升正式情报事件
- Agent绕过阻断规则继续执行任务

# 十三、开发阶段划分
> 基线 commit:40391b3
## 阶段0：安全前置
- 实现真实check_permission()，修复原auth.py恒返回True问题
- Agent独立只读账号身份
- ToolRegistry注册表实现
- 限制/隔离自由裸Cypher执行
- 服务器端持久化任务存储，不要依赖浏览器会话
- 扩展AuditEvent动作集合
- 测试账号与生产配置隔离

## 阶段1：任务与计划基础框架
AgentTask / AgentPlan / AgentStep；确定性状态机；计划审核；任务中心基础UI；暂停取消能力。

## 阶段2：本体校验与模型准入子系统
ValidationRule、ValidationRun、ModelInputContract、ModelEligibilityAssessment、ModelInputSnapshot；本体化、准入检查UI页面。

## 阶段3：科学域只读Agent
接入S1‑S3只读工具，跑通科学域验证场景。

## 阶段4：情报域只读Agent
接入I1‑I3情报域只读工具，情报域验证场景。

## 阶段5：候选生成能力
生成草稿科学主张、证据包、情报简报、冲突报告；全部输出为Artifact草稿产物。

## 阶段6：受控候选写入
权限、准入、审计全部通过后，才允许创建草稿业务对象、ReviewTask、待审核关系、证据升级提案。
> 仍然禁止Agent自动批准正式业务记录。

# 十四、建议代码目录
```

src/agents/
**init**.py
errors.py                # AgentErrorCode 异常定义
models.py                # 全部 dataclass 数据模型、枚举
state_machine.py         # Task 状态机，合法 / 非法跳转判定
registry.py              # ToolRegistry 工具注册表、ToolDefinition
context_service.py       # ContextSnapshot 构建、hash 校验、快照验证
repositories.py          # Repository 抽象基类 + InMemory 内存测试仓储
neo4j_repositories.py   # Neo4j 持久化仓储实现
neo4j_serialization.py  # Neo4j 节点对象序列化 / 反序列化
permission_service.py    # 权限判定服务（用户 + Agent 权限交集）
approval_service.py      # 审批 CRUD、消费审批、禁止自批
task_service.py          # AgentTask 创建、绑定计划、提交审核
artifact_service.py      # AgentArtifact 创建、checksum 哈希、送审
execution_service.py     # Agent 最小执行器；执行工具步骤，状态流转
intervention_service.py  # 人工干预：暂停 / 恢复 / 取消 / 请求重规划
context_lifecycle_service.py # ContextSnapshot 失效逻辑
result_review_service.py # Artifact 结果审核，联动任务状态
neo4j_command_service.py # Neo4j 事务化命令（任务状态 + 审计原子写）
runtime.py               # AgentRuntime，装配全部服务，Dash 页面使用
scientific_s1_service.py # SCI‑S1 固定模板任务创建服务
tools/
**init**.py
base.py             # AgentTool 抽象基类，ToolExecutionContext,ToolResult
scientific_read_tools.py
scientific_draft_tools.py
intelligence_read_tools.py
intelligence_draft_tools.py

src/validation/
rule_service.py
src/models/
contract_service.py
eligibility_service.py
input_snapshot_service.py

pages/agents/
task_center.py         # Dash UI：Agent 任务中心、详情、审批、执行操作

migrations/v08_agent_validation/
001_agent_foundation.py # Neo4j 约束、索引迁移脚本

tests/agents/
test_state_machine.py
test_tool_registry.py
test_context_isolation.py
test_repositories.py
test_permission_service.py
test_approval_service.py
test_task_service.py
test_artifact_service.py
test_scientific_s1_tool.py
test_execution_service.py
test_context_repository.py
test_result_review_service.py
test_intervention_service.py

```

# 十五、分批实现说明（开发迭代顺序）
## 第一批：Agent基础层
输出：
1. AgentTask / AgentPlan / AgentStep / ContextSnapshot模型
2. 确定性状态机，拦截非法跳转
3. ToolRegistry工具注册
4. ContextSnapshot稳定SHA256‑hash，防篡改
5. InMemory内存仓储，单元测试
> 不依赖Neo4j、不调用DeepSeek，不写正式业务数据。
> 缺失：Neo4j持久层、权限、审批、执行器、UI页面。

## 第二批：权限、审批、审计、task_service
输出：
1. AgentApproval审批模型；禁止提交人审批自己；部分批准必须scope；审批可以被消费一次
2. PermissionService权限交集判定，修复auth.py check_permission恒True问题，补齐analyst角色
3. AuditEvent扩展action_type集合；审计适配器内存/Neo4j两套实现
4. AgentTaskService：创建任务，绑定计划，提交计划审核
> 缺失：Neo4j正式仓储、执行器、Dash页面。

## 第三批：Artifact产物、Neo4j仓储、S1工具、最小执行器
输出：
1. AgentArtifact带checksum版本管理产物模型
2. Neo4j全套仓储实现；Schema迁移脚本约束索引
3. Scientific S1：实验批次完整性只读工具BatchCompletenessTool
4. AgentExecutionService最小执行器；执行注册工具，输出Artifact产物；步骤失败记录错误；暂停/取消拦截执行。
> 限制：没有LLM规划生成计划；S1使用固定模板计划；无多步骤自动调度；没有结果审核联动；没有页面。

## 第四批：ContextSnapshot Neo4j仓储，结果审核联动，最小Dash工作台
输出：
1. ContextSnapshot Neo4j持久仓储；快照失效生命周期服务
2. AgentResultReviewService：Artifact结果审批，联动Task状态机；APPROVED / PARTIALLY_APPROVED / NEEDS_REVISION / REJECTED状态流转。
3. 最小Dash页面 pages/agents/task_center.py；任务列表，创建S1任务，计划审批，执行，结果批准。
> 限制：只跑S1单步骤任务；不调用LLM生成计划；无暂停取消UI按钮；没有完整审计时间线；事务不完全原子。

## 第五批：人工干预（暂停、恢复、取消、请求重规划），事务化Neo4j命令服务
输出：
1. AgentIntervention人工干预模型，仓储Neo4j实现；记录每次人工干预前后状态。
2. Neo4jAgentCommandService，实现任务状态变更+AuditEvent**同一个数据库事务**，保证原子性。
3. InterventionService：pause/resume/cancel/request_replan服务接口。
> 限制：UI页面按钮还没有全部对接；还没有实现计划退回重规划生成新版计划；尚未实现情报域S2‑S3/I1‑I3；尚未完整实现模型准入整套业务。

# 十六、待确认事项（不阻碍阶段0‑2开发，影响后续模型调用、上线验收）
1. Agent编排框架选型
2. 是否使用独立Worker任务队列Redis
3. 任务最大运行超时时间
4. 是否支持断点续跑
5. 首轮验证数据量规模
6. 正式科学域、情报域审核人账号
7. 哪些候选对象允许写入Neo4j
8. 模型提示词、输出记录保存期限
9. DeepSeek部署位置（本地/API），哪些字段允许传给模型
10. 模型调用成本限额
11. 第一个正式可用ModelInputContract内容
12. M1/M2模型是否纳入本验证
13. 正式模型版本管理策略
14. 测试环境与生产环境隔离策略

# 十七、重要安全约束（开发全程必须遵守）
1. LLM模型永远不能拿到数据库写凭据；所有写操作全部通过业务服务层。
2. Agent拥有独立最小权限服务身份，不能复用admin账号权限。
3. 动态生成Cypher查询不能作为安全边界；只读查询使用只读数据库会话。
4. 所有审批记录必须记录审批人；提交者**严禁审批自己提交的任务/计划**。
5. ContextSnapshot发生hash变更直接判定快照无效，禁止送入模型。
6. 审计事件写入失败：任务标记FAILED，禁止发布任何业务产物，不能吞掉异常。
7. Agent输出全部是草稿Artifact；**任何Agent输出不能直接升级为正式业务事实，必须经过人工审核流程。**
```