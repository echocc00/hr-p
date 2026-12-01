<!--
  档案页（案件详情）—— 一个候选人的**全部材料与作业面**

  语义要点：
  - **档案 = 案件**（用户决策①）：本页顶部是档案信息（客户信息），下面挂材料与作业；
  - 事件时间轴是「这个案件上发生过什么」的唯一落点（后端事件表只追加）；
  - 事件类型给中文名，阶段变更给**人话**摘要（「待筛 → 待沟通」），
    其余事件给键值摘要 —— 顾问看的是事实，不是 JSON；
  - 载荷只展示后端给的事实字段，页面不做二次加工（不推测、不补写）；
  - 沟通轮次是「多轮迭代」的**容器**：每轮显示序号、状态、目标、小结，
    以及**挂在该轮上的沟通记录**；没归轮的沟通单独列一栏（不藏起来）；
  - **沟通提纲**是「这次电话怎么聊」的产物：五段（本次目标 / 必问清单 /
    建议话术 / 风险预警 / 收尾确认项）**原样展示** —— 后端给什么就显示什么，
    前端不解析、不改写、不补写（提纲正文是自由文本）；
  - **AI 提取待确认区**：简历上传后 AI 抽到的信息放在这里，顾问点「应用到档案」
    才写档案 —— 前端**不自己拼字段去改档案**（口径在后端，用户决策② / N2）。
-->
<template>
  <div class="p-4 flex flex-col gap-4">
    <header class="flex items-start justify-between gap-2 flex-wrap">
      <div>
        <h1 class="text-sm font-medium">候选人档案</h1>
        <p v-if="caseInfo" class="text-xs text-g-600 mt-1" data-testid="case-summary">
          {{ caseInfo.name || "—" }}
          <span v-if="caseInfo.job_title"> · {{ caseInfo.job_title }}</span>
          <span v-if="caseInfo.job_company"> · {{ caseInfo.job_company }}</span>
          <span> · {{ stageText(caseInfo.stage) }}</span>
        </p>
      </div>
      <div class="flex items-center gap-2">
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          :disabled="prepLoading || !caseId"
          data-testid="call-prep-button"
          @click="generateCallPrep"
        >
          {{ prepLoading ? "生成中…" : "生成沟通提纲" }}
        </button>
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          :disabled="loading"
          @click="loadDetail"
        >
          刷新
        </button>
      </div>
    </header>

    <p v-if="errorMsg" class="text-xs text-danger" role="alert" data-testid="case-detail-error">
      {{ errorMsg }}
    </p>
    <p v-if="prepError" class="text-xs text-danger" role="alert" data-testid="call-prep-error">
      {{ prepError }}
    </p>

    <!--
      ⓿ 案件流程图（两行流程链）：上行阶段链、下行轮次链。
      放在最上面 —— 「现在在哪个阶段 / 聊到第几轮 / 这一轮什么状态」是进页面第一眼
      就要知道的事；细节仍以下方各区块为准（流程图只做**定位**，不替代内容）。
    -->
    <CaseProgressFlow v-if="caseInfo" :stage="caseInfo.stage" :rounds="rounds" />

    <!-- ① 档案信息（客户信息） -->
    <section
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="case-profile-section"
    >
      <h2 class="text-sm font-medium mb-2">档案信息</h2>
      <div class="grid grid-cols-2 lg:grid-cols-3 gap-3">
        <label class="flex flex-col gap-1 text-xs">
          <span>姓名</span>
          <input
            v-model="profileForm.name"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-name"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>手机号</span>
          <input
            v-model="profileForm.phone"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-phone"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>微信</span>
          <input
            v-model="profileForm.wechat"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-wechat"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>邮箱</span>
          <input
            v-model="profileForm.email"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-email"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>来源渠道</span>
          <input
            v-model="profileForm.source"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-source"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>当前公司</span>
          <input
            v-model="profileForm.current_company"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-current-company"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>当前职位</span>
          <input
            v-model="profileForm.current_title"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-current-title"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>期望薪资</span>
          <input
            v-model="profileForm.expected_salary"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-expected-salary"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>意向强度</span>
          <select
            v-model="profileForm.intention"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-intention"
          >
            <option value="">未填</option>
            <option v-for="item in INTENTION_OPTIONS" :key="item.value" :value="item.value">
              {{ item.label }}
            </option>
          </select>
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>标签</span>
          <input
            v-model="profileForm.tags"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-tags"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs grow col-span-2 lg:col-span-3">
          <span>备注</span>
          <textarea
            v-model="profileForm.notes"
            rows="2"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="profile-notes"
          />
        </label>
      </div>
      <div class="flex gap-2 mt-3">
        <button
          type="button"
          class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
          :disabled="savingProfile"
          data-testid="profile-save"
          @click="saveProfile"
        >
          {{ savingProfile ? "保存中…" : "保存档案" }}
        </button>
      </div>
    </section>

    <!-- ② 材料区：简历 + AI 提取待确认 -->
    <section
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="case-material-section"
    >
      <div class="flex items-center justify-between gap-2 flex-wrap">
        <h2 class="text-sm font-medium">材料</h2>
        <form class="flex gap-2 items-center" @submit.prevent="submitUpload">
          <input ref="fileInput" type="file" accept=".pdf,.doc,.docx" data-testid="resume-file" />
          <button
            type="submit"
            class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
            :disabled="uploading"
            data-testid="resume-upload"
          >
            {{ uploading ? "上传中…" : "上传简历" }}
          </button>
        </form>
      </div>

      <table class="w-full text-xs mt-2">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">文件名</th>
            <th class="py-1">解析状态</th>
            <th class="py-1">AI 抽取</th>
            <th class="py-1">上传时间</th>
            <th class="py-1">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in resumes" :key="item.id" class="border-t border-(--default-border)">
            <td class="py-1">{{ item.file_name }}</td>
            <td class="py-1">{{ resumeStatusText(item.status) }}</td>
            <td class="py-1">{{ structureStatusText(item.structure_status) }}</td>
            <td class="py-1">{{ item.created_time || "—" }}</td>
            <td class="py-1">
              <div class="flex gap-2 items-center flex-wrap">
                <button
                  type="button"
                  class="px-2 py-1 rounded border border-(--default-border)"
                  :disabled="runningResumeId === item.id"
                  data-testid="run-diagnosis"
                  @click="runDiagnosis(item)"
                >
                  开始诊断
                </button>
                <button
                  type="button"
                  class="px-2 py-1 rounded border border-(--default-border)"
                  :disabled="reextractingResumeId === item.id"
                  data-testid="resume-reextract"
                  @click="reextract(item)"
                >
                  重抽
                </button>
                <button
                  type="button"
                  class="px-2 py-1 rounded border border-(--default-border)"
                  :disabled="!item.structure"
                  data-testid="profile-apply"
                  @click="applyProfile(item)"
                >
                  应用到档案
                </button>
              </div>
            </td>
          </tr>
          <tr v-if="!resumes.length">
            <td colspan="5" class="py-3 text-g-600">还没有上传简历</td>
          </tr>
        </tbody>
      </table>

      <!-- AI 提取待确认：原样展示后端给的内容，不解析、不改写 -->
      <div v-if="pendingStructure" class="mt-3 pt-3 border-t border-(--default-border)">
        <h3 class="text-xs font-medium">AI 提取到（待确认，尚未写入档案）</h3>
        <ul class="mt-1 flex flex-col gap-1 text-xs" data-testid="structure-preview">
          <li v-if="pendingStructure.name">姓名：{{ pendingStructure.name }}</li>
          <li v-if="pendingStructure.phone">手机号：{{ pendingStructure.phone }}</li>
          <li v-if="pendingStructure.email">邮箱：{{ pendingStructure.email }}</li>
          <li v-if="pendingStructure.summary">概述：{{ pendingStructure.summary }}</li>
          <li v-for="(exp, index) in pendingStructure.experiences ?? []" :key="index">
            经历{{ index + 1 }}：{{ exp.company || "—" }} · {{ exp.title || "—" }}
            <span v-if="exp.period">（{{ exp.period }}）</span>
            <span v-for="bullet in exp.bullets ?? []" :key="bullet"> · {{ bullet }}</span>
          </li>
          <li v-if="pendingStructure.skills?.length">技能：{{ pendingStructure.skills.join("、") }}</li>
        </ul>
      </div>

      <p v-if="structureError" class="text-xs text-danger mt-2" data-testid="structure-error">
        {{ structureError }}
      </p>
    </section>

    <section
      v-if="callPrep"
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="call-prep-section"
    >
      <h2 class="text-sm font-medium mb-2">
        沟通提纲
        <span v-if="callPrepRoundNo !== null" class="text-g-600 text-xs">· 第 {{ callPrepRoundNo }} 轮</span>
      </h2>
      <div class="flex flex-col gap-3">
        <div v-for="part in CALL_PREP_PARTS" :key="part.key">
          <h3 class="text-xs font-medium text-g-700">{{ part.title }}</h3>
          <p
            class="text-xs mt-1 whitespace-pre-wrap"
            :data-testid="`call-prep-${part.key}`"
          >
            {{ callPrep[part.key] || "—" }}
          </p>
        </div>
      </div>
    </section>

    <!-- ③ 沟通区：轮次 + 录入沟通记录 -->
    <section
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="case-communication-section"
    >
      <div class="flex items-center justify-between gap-2 flex-wrap">
        <h2 class="text-sm font-medium">
          沟通
          <!-- 轮次数显式写出来：使用者要一眼知道「已经聊了几轮」 -->
          <span class="text-g-600 text-xs" data-testid="case-round-count">{{ rounds.length }} 轮</span>
        </h2>
        <button
          type="button"
          class="px-3 py-1 rounded border border-(--default-border) text-xs"
          :disabled="creatingRound"
          data-testid="round-create"
          @click="createRound"
        >
          {{ creatingRound ? "创建中…" : "新建一轮沟通" }}
        </button>
      </div>

      <div
        v-for="round in rounds"
        :key="round.id"
        class="py-2 border-t border-(--default-border)"
        data-testid="case-round-item"
      >
        <div class="flex items-center gap-2 text-xs flex-wrap">
          <span class="font-medium">第 {{ round.round_no }} 轮</span>
          <span class="text-g-600">{{ roundStatusText(round.status) }}</span>
          <span v-if="round.started_at" class="text-g-600">{{ round.started_at }}</span>
          <!-- 轮次状态流转：只给后端认的四个状态 -->
          <select
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            :value="round.status ?? 0"
            data-testid="round-status-select"
            @change="changeRoundStatus(round, $event)"
          >
            <option v-for="item in ROUND_STATUS_OPTIONS" :key="item.value" :value="item.value">
              {{ item.label }}
            </option>
          </select>
          <!--
            诊断本轮聊天记录（call 场景）：诊断的是**这一轮的沟通记录**，不是简历 →
            报告 scene=call、绑 round_id、不绑简历 → 落地后跳「诊断工作台」看漏洞卡。
            **只在该轮真有沟通记录时才给入口** —— 空轮次点了必然被后端拒（「该轮尚无沟通记录」）。
          -->
          <button
            v-if="communicationsOf(round.id).length"
            type="button"
            class="px-2 py-1 rounded border border-(--default-border) text-xs disabled:opacity-50"
            :disabled="chatDiagnosingRoundId === round.id"
            data-testid="round-chat-diagnose"
            @click="diagnoseRoundChat(round)"
          >
            {{ chatDiagnosingRoundId === round.id ? "诊断中…" : "诊断本轮聊天记录" }}
          </button>
        </div>
        <p v-if="round.goal" class="text-xs mt-1">目标：{{ round.goal }}</p>
        <p v-if="round.summary" class="text-xs mt-1">小结：{{ round.summary }}</p>
        <ul class="mt-1 flex flex-col gap-1">
          <li
            v-for="item in communicationsOf(round.id)"
            :key="item.id"
            class="text-xs"
            data-testid="case-communication-item"
          >
            <!--
              记录级「目标」：**轮次已经有目标时不再重复显示**（轮次目标是这一轮的目标，
              记录目标多半是同一句话，重复两行很难看）；轮次没目标时才显示记录的目标
              —— 那是唯一一份，不显示就是丢信息。
            -->
            <p v-if="item.goal && !round.goal">目标：{{ item.goal }}</p>
            <p v-if="item.discussed">聊到：{{ item.discussed }}</p>
            <p v-if="item.concerns">顾虑：{{ item.concerns }}</p>
            <p v-if="item.outcome">结论：{{ item.outcome }}</p>
            <p v-if="item.next_action">下一步：{{ item.next_action }}</p>
          </li>
        </ul>
      </div>
      <p v-if="!rounds.length" class="py-3 text-g-600 text-xs" data-testid="case-rounds-empty">
        暂无沟通轮次
      </p>

      <div v-if="looseCommunications.length" class="mt-2 pt-2 border-t border-(--default-border)">
        <h3 class="text-xs font-medium">未归轮次的沟通</h3>
        <ul class="mt-1 flex flex-col gap-1">
          <li
            v-for="item in looseCommunications"
            :key="item.id"
            class="text-xs"
            data-testid="case-communication-item"
          >
            <p v-if="item.discussed">聊到：{{ item.discussed }}</p>
            <p v-if="item.outcome">结论：{{ item.outcome }}</p>
          </li>
        </ul>
      </div>

      <!-- 聊天记录材料（录音 / 文字）：上传 → 转写 → 抽取草稿 → 顾问确认才落沟通记录 -->
      <div
        class="mt-3 pt-3 border-t border-(--default-border) flex flex-col gap-2"
        data-testid="case-recording-section"
      >
        <h3 class="text-xs font-medium">聊天记录材料（录音 / 文字）</h3>
        <form class="flex flex-col gap-2" data-testid="recording-form" @submit.prevent="submitRecording">
          <!--
            **归属轮次**：默认最新一轮。材料带轮次 → 确认落沟通记录时沿用它
            （不归属就落「未归轮次」，档案页按轮次看不到）。
          -->
          <label class="flex flex-col gap-1 text-xs">
            <span>所属轮次</span>
            <select
              v-model.number="recordingRoundId"
              class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
              data-testid="recording-round-select"
            >
              <option v-for="item in roundOptions" :key="item.id" :value="item.id">
                {{ item.label }}
              </option>
            </select>
          </label>
          <div class="flex gap-2 items-center flex-wrap">
            <input
              ref="recordingFileInput"
              type="file"
              accept=".mp3,.m4a,.wav,audio/mpeg,audio/mp4,audio/wav"
              data-testid="recording-file"
            />
            <button
              type="submit"
              class="px-3 py-1 rounded text-xs bg-primary text-white disabled:opacity-50"
              :disabled="uploadingRecording"
              data-testid="recording-upload"
            >
              {{ uploadingRecording ? "上传中…" : "上传并抽取" }}
            </button>
          </div>
          <label class="flex flex-col gap-1 text-xs">
            <span>或直接粘贴文字聊天记录</span>
            <textarea
              v-model="recordingText"
              rows="2"
              class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
              data-testid="recording-text"
            />
          </label>
        </form>

        <ul class="flex flex-col gap-2" data-testid="recording-list">
          <li
            v-for="item in recordings"
            :key="item.id"
            class="text-xs border border-(--default-border) rounded p-2 flex flex-col gap-1"
            data-testid="recording-item"
          >
            <div class="flex items-center justify-between gap-2">
              <span>{{ item.file_name }}</span>
              <span class="text-g-600">{{ recordingStatusText(item.status) }}</span>
            </div>
            <p v-if="item.transcript" class="whitespace-pre-wrap">转写：{{ item.transcript }}</p>
            <p v-if="item.error" class="text-danger" data-testid="recording-error">{{ item.error }}</p>
            <!-- 草稿原样展示，不解析、不改写（后端口径） -->
            <div v-if="item.draft" class="flex flex-col gap-0.5">
              <p v-if="item.draft.goal">目标：{{ item.draft.goal }}</p>
              <p v-if="item.draft.discussed">聊到：{{ item.draft.discussed }}</p>
              <p v-if="item.draft.concerns">顾虑：{{ item.draft.concerns }}</p>
              <p v-if="item.draft.outcome">结论：{{ item.draft.outcome }}</p>
              <p v-if="item.draft.next_action">下一步：{{ item.draft.next_action }}</p>
            </div>
            <div class="flex gap-2 items-center">
              <button
                v-if="item.draft && !item.confirmed_communication_id"
                type="button"
                class="px-2 py-1 rounded border border-(--default-border) self-start disabled:opacity-50"
                :disabled="confirmingRecordingId === item.id"
                data-testid="recording-confirm"
                @click="confirmRecording(item)"
              >
                {{ confirmingRecordingId === item.id ? "确认中…" : "确认并落沟通记录" }}
              </button>
              <span
                v-if="item.confirmed_communication_id"
                class="text-g-600"
                data-testid="recording-confirmed"
              >
                已落沟通记录 #{{ item.confirmed_communication_id }}
              </span>
            </div>
          </li>
          <li v-if="!recordings.length" class="text-xs text-g-600">还没有上传聊天记录材料</li>
        </ul>
      </div>

      <!-- 录入沟通记录 -->
      <form
        class="mt-3 pt-3 border-t border-(--default-border) flex flex-col gap-2"
        data-testid="communication-form"
        @submit.prevent="submitCommunication"
      >
        <h3 class="text-xs font-medium">录入沟通记录</h3>
        <!--
          **归属轮次**：默认最新一轮，用户可改。
          不归属就落「未归轮次」→ 档案页按轮次看**看不到这条**（实测缺陷：
          每轮下面都是空的，所有对话堆在页面最底部的「未归轮次的沟通」区）。
        -->
        <label class="flex flex-col gap-1 text-xs">
          <span>所属轮次</span>
          <select
            v-model.number="communicationRoundId"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="communication-round-select"
          >
            <option v-for="item in roundOptions" :key="item.id" :value="item.id">
              {{ item.label }}
            </option>
          </select>
        </label>
        <p v-if="!rounds.length" class="text-xs text-g-600">
          还没有沟通轮次 —— 先点「新建一轮沟通」，这条记录才会归到某一轮。
        </p>
        <label class="flex flex-col gap-1 text-xs">
          <span>本次目标</span>
          <input
            v-model="communicationForm.goal"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="communication-goal"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>聊到</span>
          <textarea
            v-model="communicationForm.discussed"
            rows="2"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="communication-discussed"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>候选人的顾虑</span>
          <input
            v-model="communicationForm.concerns"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="communication-concerns"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>结论</span>
          <input
            v-model="communicationForm.outcome"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="communication-outcome"
          />
        </label>
        <label class="flex flex-col gap-1 text-xs">
          <span>下一步</span>
          <input
            v-model="communicationForm.next_action"
            type="text"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="communication-next-action"
          />
        </label>
        <button
          type="submit"
          class="px-3 py-1 rounded text-xs bg-primary text-white self-start disabled:opacity-50"
          :disabled="submittingCommunication"
          data-testid="communication-submit"
        >
          {{ submittingCommunication ? "录入中…" : "录入沟通记录" }}
        </button>
      </form>
    </section>

    <!--
      ④ 面试结果判定：**AI 只给建议，顾问确认才落库**（N2）。
      两步必须分开呈现 —— 前端不能图省事做成「一键判定并落库」，
      否则就把「AI 的建议」直接写成了「事实结论」。
    -->
    <section
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="case-verdict-section"
    >
      <div class="flex items-center justify-between gap-2 flex-wrap">
        <h2 class="text-sm font-medium">面试结果判定</h2>
        <div class="flex items-center gap-2">
          <!-- 判定按轮次：默认「最新一轮有沟通记录的轮次」（与后端同口径） -->
          <select
            v-if="verdictRoundOptions.length"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent text-xs"
            :value="effectiveVerdictRoundId ?? ''"
            data-testid="verdict-round-select"
            @change="selectVerdictRound($event)"
          >
            <option v-for="item in verdictRoundOptions" :key="item.id" :value="item.id">
              第 {{ item.round_no }} 轮
            </option>
          </select>
          <button
            type="button"
            class="px-3 py-1 rounded border border-(--default-border) text-xs disabled:opacity-50"
            :disabled="verdictJudging"
            data-testid="verdict-judge"
            @click="judgeVerdict"
          >
            {{ verdictJudging ? "判定中…" : "判定面试结果" }}
          </button>
        </div>
      </div>
      <p class="text-xs text-g-600 mt-1">
        AI 只给建议，不落库；结论需顾问确认后才写入轮次小结并流转阶段。
      </p>

      <div
        v-if="verdictSuggestion"
        class="mt-2 pt-2 border-t border-(--default-border) flex flex-col gap-2"
        data-testid="verdict-panel"
      >
        <p class="text-xs">
          建议判定：<span class="font-medium" data-testid="verdict-suggestion">{{ verdictSuggestion.verdict_label }}</span>
        </p>
        <p v-if="verdictSuggestion.reason" class="text-xs">理由：{{ verdictSuggestion.reason }}</p>
        <p v-if="verdictSuggestion.evidence" class="text-xs">依据：{{ verdictSuggestion.evidence }}</p>

        <label class="text-xs flex items-center gap-2">
          确认判定
          <select
            v-model="verdictValue"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="verdict-value"
          >
            <option v-for="(label, value) in VERDICT_LABELS" :key="value" :value="value">
              {{ label }}
            </option>
          </select>
        </label>
        <label class="text-xs flex flex-col gap-1">
          确认理由（必填）
          <textarea
            v-model="verdictReason"
            rows="2"
            class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
            data-testid="verdict-reason"
          ></textarea>
        </label>
        <button
          type="button"
          class="px-3 py-1 rounded text-xs bg-primary text-white self-start disabled:opacity-50"
          :disabled="verdictConfirming"
          data-testid="verdict-confirm"
          @click="confirmVerdict"
        >
          {{ verdictConfirming ? "确认中…" : "确认并落库" }}
        </button>
      </div>
    </section>

    <!-- ⑤ 推进区：阶段流转 -->
    <section
      class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)"
      data-testid="case-stage-section"
    >
      <h2 class="text-sm font-medium mb-2">推进</h2>
      <div class="flex items-center gap-2 text-xs flex-wrap">
        <span>当前阶段：{{ stageText(caseInfo?.stage) }}</span>
        <!--
          阶段流转：**只展示后端给的合法去向**（allowed_next_stages），
          前端不再用 `(stage + 1) % 6` 猜下一步 —— 猜法在「已流失」这种终态上
          会发出必然被拒的请求（5→0）。无合法去向时整个控件不渲染。
        -->
        <select
          v-if="caseInfo?.allowed_next_stages?.length"
          class="px-2 py-1 rounded border border-(--default-border) bg-transparent"
          data-testid="case-stage-select"
          @change="advanceStage($event)"
        >
          <option value="">流转阶段…</option>
          <option v-for="target in caseInfo.allowed_next_stages" :key="target" :value="target">
            {{ stageText(target) }}
          </option>
        </select>
      </div>
    </section>

    <!-- ⑥ 事件时间轴 -->
    <section class="p-4 rounded-lg bg-(--default-box-color) border border-(--default-border)">
      <h2 class="text-sm font-medium mb-2">事件时间轴</h2>
      <table class="w-full text-xs" data-testid="case-timeline">
        <thead>
          <tr class="text-left text-g-600">
            <th class="py-1">发生时间</th>
            <th class="py-1">事件类型</th>
            <th class="py-1">摘要</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="event in events"
            :key="event.id"
            class="border-t border-(--default-border)"
            data-testid="case-event-row"
          >
            <td class="py-1">{{ event.occurred_at || "—" }}</td>
            <td class="py-1">
              {{ eventTypeLabel(event.event_type) }}
              <span class="text-g-600">{{ eventTypeRaw(event.event_type) }}</span>
            </td>
            <td class="py-1" data-testid="case-event-summary">{{ payloadSummary(event) }}</td>
          </tr>
          <tr v-if="!events.length">
            <td colspan="3" class="py-3 text-g-600" data-testid="case-timeline-empty">
              暂无事件
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>

<script setup lang="ts">
import { ElMessage } from "element-plus";

import CaseAPI, {
  type CallPrep,
  type CaseCommunication,
  type CaseEvent,
  type CaseRound,
  type CaseTable,
} from "@/api/module_coach/case";
import DiagnosisAPI from "@/api/module_coach/diagnosis";
import RecordingAPI, { type RecordingTable } from "@/api/module_coach/recording";
import ResumeAPI, { type ResumeTable } from "@/api/module_coach/resume";
import VerdictAPI, {
  VERDICT_LABELS,
  type VerdictTable,
  type VerdictValue,
} from "@/api/module_coach/verdict";
import CaseProgressFlow from "./components/CaseProgressFlow.vue";

/** 案件阶段（与后端 coach_case.stage 注释一致） */
const STAGE_TEXT: string[] = ["待筛", "待沟通", "辅导中", "已面试", "已成交", "已流失"];

/** 沟通轮次状态（与后端 coach_case_round.status 注释一致） */
const ROUND_STATUS_TEXT: string[] = ["准备中", "沟通中", "已复盘", "已放弃"];

/** 轮次状态下拉项（值 = 后端 status 口径） */
const ROUND_STATUS_OPTIONS: { value: number; label: string }[] = [
  { value: 0, label: "准备中" },
  { value: 1, label: "沟通中" },
  { value: 2, label: "已复盘" },
  { value: 3, label: "已放弃" },
];

/** 意向强度选项（值 = 后端 intention 口径） */
const INTENTION_OPTIONS: { value: number; label: string }[] = [
  { value: 0, label: "未知" },
  { value: 1, label: "很低" },
  { value: 2, label: "较低" },
  { value: 3, label: "一般" },
  { value: 4, label: "较高" },
  { value: 5, label: "很高" },
];

/** 简历解析状态（与后端 coach_resume.status 注释一致） */
const RESUME_STATUS_TEXT: string[] = ["待解析", "已解析", "解析失败"];

/** 结构化抽取状态（与后端 coach_resume.structure_status 注释一致） */
const STRUCTURE_STATUS_TEXT: string[] = ["未抽取", "已抽取", "抽取失败"];

/** 聊天记录材料处理状态（与后端 coach_recording.status 注释一致） */
const RECORDING_STATUS_TEXT: string[] = ["待处理", "已转写", "已抽取", "失败"];

/**
 * 提纲五段（与后端 coach_call_prep 的列一一对应）
 *
 * 顺序 = 猎头打电话时的使用顺序：先定目标，再问必问项，然后话术、风险、收尾。
 */
const CALL_PREP_PARTS: { key: keyof CallPrep; title: string }[] = [
  { key: "goals", title: "本次目标" },
  { key: "must_ask", title: "必问清单" },
  { key: "talking_points", title: "建议话术" },
  { key: "risks", title: "风险预警" },
  { key: "closings", title: "收尾确认项" },
];

/** 事件类型中文名（后端字面量 → 人话；未登记的类型原样显示，不吞） */
const EVENT_TYPE_TEXT: Record<string, string> = {
  "case.stage_changed": "阶段变更",
  "diagnosis.completed": "诊断完成",
  "communication.created": "录入沟通",
  "callprep.generated": "生成提纲",
};

const route = useRoute();
const router = useRouter();

/**
 * **本页自己的路由 path**（组件创建那一刻的）。
 *
 * **为什么必须记住它**：`?id=` 是「页面承载自己的实体 id」的通用约定 ——
 * 案件详情用 `?id=<案件 id>`，诊断工作台用 `?id=<报告 id>`（两个页面共用同一个参数名）。
 * KeepAlive 的缓存键是**叶子 path**（`layouts/fa-page-content/index.vue::routeViewCacheKey`），
 * query 变化**不新建实例** → 跳去诊断工作台时，本页的实例**还在缓存里**，
 * 而 `route.query.id` 已经变成**报告 id**。
 *
 * 不判路由的话，本页会把报告 id 当案件 id 去查 → 一片「案件不存在或无权查看」。
 */
const detailPath = route.path;

const caseInfo = ref<CaseTable | null>(null);
const events = ref<CaseEvent[]>([]);
const rounds = ref<CaseRound[]>([]);
const communications = ref<CaseCommunication[]>([]);
const resumes = ref<ResumeTable[]>([]);
const recordings = ref<RecordingTable[]>([]);
const loading = ref(false);
const errorMsg = ref("");
const callPrep = ref<CallPrep | null>(null);
const prepLoading = ref(false);
const prepError = ref("");

const savingProfile = ref(false);
const uploading = ref(false);
const runningResumeId = ref<number | null>(null);
const reextractingResumeId = ref<number | null>(null);
const creatingRound = ref(false);
const submittingCommunication = ref(false);
const uploadingRecording = ref(false);
const confirmingRecordingId = ref<number | null>(null);

/** 录音上传控件（上传后要清空，否则同一文件不能重复选） */
const recordingFileInput = ref<HTMLInputElement | null>(null);

/** 直接粘贴的文字聊天记录 */
const recordingText = ref("");

/** 简历上传控件（上传后要清空，否则同一文件不能重复选） */
const fileInput = ref<HTMLInputElement | null>(null);

/** 档案信息表单（客户信息） */
const profileForm = reactive<{
  name: string;
  phone: string;
  wechat: string;
  email: string;
  source: string;
  current_company: string;
  current_title: string;
  expected_salary: string;
  intention: string;
  tags: string;
  notes: string;
}>({
  name: "",
  phone: "",
  wechat: "",
  email: "",
  source: "",
  current_company: "",
  current_title: "",
  expected_salary: "",
  intention: "",
  tags: "",
  notes: "",
});

/** 沟通记录录入表单 */
const communicationForm = reactive<{
  goal: string;
  discussed: string;
  concerns: string;
  outcome: string;
  next_action: string;
}>({
  goal: "",
  discussed: "",
  concerns: "",
  outcome: "",
  next_action: "",
});

/**
 * 当前案件的 id。
 *
 * **只在「案件详情」这条路由上才有值** —— `?id=` 在别的页面是**别的实体 id**
 * （诊断工作台是报告 id）。跳走时这里是 null，本页也就不会拿别人的 id 去查案件。
 */
const caseId = computed(() => {
  if (route.path !== detailPath) return null;
  const raw = route.query.id;
  const value = Array.isArray(raw) ? raw[0] : raw;
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : null;
});

function stageText(stage?: number): string {
  return STAGE_TEXT[stage ?? 0] ?? "未知";
}

/** 轮次状态中文名 */
function roundStatusText(status?: number): string {
  return ROUND_STATUS_TEXT[status ?? 0] ?? "未知";
}

function resumeStatusText(status?: number): string {
  return RESUME_STATUS_TEXT[status ?? 0] ?? "未知";
}

function structureStatusText(status?: number): string {
  return STRUCTURE_STATUS_TEXT[status ?? 0] ?? "未知";
}

/** 聊天记录材料处理状态中文名 */
function recordingStatusText(status?: number): string {
  return RECORDING_STATUS_TEXT[status ?? 0] ?? "未知";
}

/** 挂在某一轮上的沟通记录 */
function communicationsOf(roundId?: number): CaseCommunication[] {
  if (roundId === undefined || roundId === null) return [];
  return communications.value.filter((item) => item.round_id === roundId);
}

/* ── 沟通记录归属哪一轮（实测缺陷：不归属 → 档案页每轮下面都是空的）────────── */

/**
 * 轮次下拉选项（按轮次序号升序）。
 *
 * **为什么必须有这个选择**：沟通记录若不落轮次，候选人档案页就**看不到
 * 「哪一轮聊了什么」** —— 每轮下面都是空的，所有对话堆在页面最底部的
 * 「未归轮次的沟通」区，还分不清哪条属于哪几轮。
 */
const roundOptions = computed(() =>
  rounds.value.map((round) => ({
    id: round.id,
    label: round.goal ? `第 ${round.round_no} 轮 · ${round.goal}` : `第 ${round.round_no} 轮`,
  })),
);

/** 最新一轮（轮次序号最大的那轮）—— 默认归属 */
const latestRound = computed(() => rounds.value[rounds.value.length - 1] ?? null);

/** 录入沟通记录时归属哪一轮（默认最新一轮；null = 未归轮次） */
const communicationRoundId = ref<number | null>(null);
/** 上传聊天记录材料时归属哪一轮（默认最新一轮；null = 未归轮次） */
const recordingRoundId = ref<number | null>(null);

/**
 * 轮次加载完后同步默认选中项。
 *
 * **保留用户已选的那一轮**（轮次状态流转等操作会重跑 loadDetail，
 * 不能把用户选好的「第 1 轮」重置回最新一轮）；选的那一轮要是没了
 * （被删/换案件）→ 回到最新一轮。
 */
function syncRoundSelection(): void {
  const latestId = latestRound.value?.id ?? null;
  const exists = (id: number | null): boolean => id !== null && rounds.value.some((round) => round.id === id);
  if (!exists(communicationRoundId.value)) communicationRoundId.value = latestId;
  if (!exists(recordingRoundId.value)) recordingRoundId.value = latestId;
}

/** 没归到任何一轮的沟通（不藏起来 —— 单列一栏） */
const looseCommunications = computed(() => communications.value.filter((item) => !item.round_id));

/* ── 聊天记录诊断（call 场景）──────────────────────────────── */
const chatDiagnosingRoundId = ref<number | null>(null);

/* ── 面试结果判定（AI 给建议 → 顾问确认才落库）────────────────── */
const verdictJudging = ref(false);
const verdictConfirming = ref(false);
/** AI 给的判定建议（**未落库**） */
const verdictSuggestion = ref<VerdictTable | null>(null);
/** 顾问最终确认的判定（可改 AI 的建议） */
const verdictValue = ref<VerdictValue>("uncertain");
/** 顾问的确认理由（必填，默认带 AI 的理由） */
const verdictReason = ref("");
/** 顾问显式选中的轮次（null = 取最新一轮有沟通记录的轮次） */
const verdictRoundId = ref<number | null>(null);

/** 可判定的轮次：**有沟通记录**的轮次（没沟通记录判不了） */
const verdictRoundOptions = computed(() =>
  rounds.value.filter((round) => communicationsOf(round.id).length > 0),
);

/**
 * 实际用于判定的轮次。
 *
 * 默认「**最新一轮有沟通记录的轮次**」—— 与后端 `resolve_round_communications()`
 * 同一口径（不给 round_id 时取最新一轮），否则前端与后端会判到不同的轮次。
 */
const effectiveVerdictRoundId = computed<number | null>(() => {
  if (verdictRoundId.value !== null) return verdictRoundId.value;
  const options = verdictRoundOptions.value;
  return options.length ? (options[options.length - 1]?.id ?? null) : null;
});

/**
 * 待确认的 AI 抽取结果（取第一份有结构的简历）
 *
 * **只展示，不自动写档案** —— 顾问点「应用到档案」才落（N2）。
 */
const pendingStructure = computed(() => {
  for (const item of resumes.value) {
    if (item.structure) return item.structure;
  }
  return null;
});

/** 抽取失败的原因（取第一份失败的简历） */
const structureError = computed(() => {
  for (const item of resumes.value) {
    if (item.structure_status === 2) return item.structure_error || "抽取失败";
  }
  return "";
});

/**
 * 提纲归属的**轮次序号**
 *
 * 给顾问看的是「第几轮」（``round_no``），不是轮次 ID —— ID 是数据库主键，
 * 摆到界面上会被当成轮次号读（轮次 ID 与序号毫无关系）。
 */
const callPrepRoundNo = computed<number | null>(() => {
  const id = callPrep.value?.round_id;
  if (id === undefined || id === null) return null;
  return rounds.value.find((round) => round.id === id)?.round_no ?? null;
});

function eventTypeText(eventType?: string): string {
  if (!eventType) return "—";
  return EVENT_TYPE_TEXT[eventType] ?? eventType;
}

/** 事件类型中文名（未登记的类型原样显示，不吞） */
function eventTypeLabel(eventType?: string): string {
  return eventTypeText(eventType);
}

/** 事件类型字面量（有中文名时并列显示，便于与后端契约对照） */
function eventTypeRaw(eventType?: string): string {
  if (!eventType) return "";
  return EVENT_TYPE_TEXT[eventType] ? `（${eventType}）` : "";
}

/** 载荷摘要：阶段变更给人话，其余给键值对 */
function payloadSummary(event: CaseEvent): string {
  const payload = event.payload ?? {};
  if (event.event_type === "case.stage_changed" && "from" in payload && "to" in payload) {
    const from = Number(payload.from);
    const to = Number(payload.to);
    return `${stageText(from)} → ${stageText(to)}`;
  }
  const entries = Object.entries(payload);
  if (!entries.length) return "—";
  return entries.map(([key, value]) => `${key}=${String(value)}`).join(" · ");
}

function readableError(err: unknown, fallback: string): string {
  const raw = err instanceof Error ? err.message : String(err ?? "");
  return raw || fallback;
}

/** 把案件行灌进档案表单（空值统一成空串，避免表单显示 undefined） */
function fillProfileForm(info: CaseTable | null): void {
  profileForm.name = info?.name ?? "";
  profileForm.phone = info?.phone ?? "";
  profileForm.wechat = info?.wechat ?? "";
  profileForm.email = info?.email ?? "";
  profileForm.source = info?.source ?? "";
  profileForm.current_company = info?.current_company ?? "";
  profileForm.current_title = info?.current_title ?? "";
  profileForm.expected_salary = info?.expected_salary ?? "";
  profileForm.intention = info?.intention === undefined || info?.intention === null ? "" : String(info.intention);
  profileForm.tags = info?.tags ?? "";
  profileForm.notes = info?.notes ?? "";
}

async function loadDetail(): Promise<void> {
  const id = caseId.value;
  if (id === null) {
    errorMsg.value = "缺少案件 ID";
    return;
  }
  loading.value = true;
  errorMsg.value = "";
  try {
    // **录音材料列表单独容错**：它是 Stage 2 的可选能力，而权限是**登录那一刻的快照**
    // → 部署前就已登录的顾问会话里没有 recording:query → 该请求 403。
    // 若把它放进同一个 Promise.all，任一成员 reject 会让**整页**赋值都不执行
    // （档案信息、时间轴、沟通记录、简历全都不渲染）—— 一个可选功能把主作业面打空。
    const recordingList = RecordingAPI.listRecordings(id).catch(() => null);
    const [detail, timeline, roundList, communicationList, resumePage] = await Promise.all([
      CaseAPI.detailCase(id),
      CaseAPI.timeline(id),
      CaseAPI.listRounds(id),
      CaseAPI.listCommunications(id),
      ResumeAPI.listResume({ page_no: 1, page_size: 50, case_id: id }),
    ]);
    const recordingsData = await recordingList;
    caseInfo.value = detail.data.data;
    events.value = timeline.data.data ?? [];
    rounds.value = roundList.data.data ?? [];
    communications.value = communicationList.data.data ?? [];
    resumes.value = resumePage?.data?.data?.items ?? [];
    recordings.value = recordingsData?.data?.data ?? [];
    fillProfileForm(caseInfo.value);
    syncRoundSelection();
  } catch (err) {
    errorMsg.value = readableError(err, "档案加载失败");
  } finally {
    loading.value = false;
  }
}

/** 拉取聊天记录材料列表 */
async function loadRecordings(): Promise<void> {
  const id = caseId.value;
  if (id === null) return;
  try {
    const res = await RecordingAPI.listRecordings(id);
    recordings.value = res?.data?.data ?? [];
  } catch (err) {
    errorMsg.value = readableError(err, "聊天记录材料加载失败");
  }
}

/**
 * 上传聊天记录材料（录音优先，没有文件就用文字）
 *
 * **上传返回的是草稿**（AI 抽到的沟通要点），**不直接落沟通记录** ——
 * 顾问点「确认并落沟通记录」才落（N2）。
 */
async function submitRecording(): Promise<void> {
  const id = caseId.value;
  if (id === null) {
    errorMsg.value = "缺少案件 ID";
    return;
  }
  const file = recordingFileInput.value?.files?.[0];
  const text = recordingText.value.trim();
  if (!file && !text) {
    errorMsg.value = "请选择录音文件，或粘贴文字聊天记录";
    return;
  }
  uploadingRecording.value = true;
  errorMsg.value = "";
  try {
    const form = new FormData();
    if (file) {
      form.append("file", file);
    } else {
      form.append("text", text);
    }
    form.append("case_id", String(id));
    // 材料也带轮次 → 顾问点「确认并落沟通记录」时**沿用**这一轮（后端 confirm 会回落到材料上的轮次）
    if (recordingRoundId.value !== null) form.append("round_id", String(recordingRoundId.value));
    await RecordingAPI.uploadRecording(form);
    ElMessage.success("已上传，正在看抽取结果");
    if (recordingFileInput.value) recordingFileInput.value.value = "";
    recordingText.value = "";
    await loadRecordings();
  } catch (err) {
    errorMsg.value = readableError(err, "聊天记录材料上传失败");
  } finally {
    uploadingRecording.value = false;
  }
}

/** 确认草稿 → 落沟通记录（后端幂等：重复确认不会落两条） */
async function confirmRecording(item: RecordingTable): Promise<void> {
  const id = caseId.value;
  if (id === null || item.id === undefined) {
    errorMsg.value = "缺少案件 ID";
    return;
  }
  confirmingRecordingId.value = item.id;
  errorMsg.value = "";
  try {
    await RecordingAPI.confirmRecording(item.id, { case_id: id });
    ElMessage.success("已落沟通记录");
    await Promise.all([loadRecordings(), loadDetail()]);
  } catch (err) {
    errorMsg.value = readableError(err, "确认沟通记录失败");
  } finally {
    confirmingRecordingId.value = null;
  }
}

/**
 * 保存档案信息
 *
 * **只提交档案字段**（不含阶段 —— 阶段要走阶段机，见「推进」区）。
 * 空串按「清空该字段」提交（后端是局部更新：未传的字段不动）。
 */
async function saveProfile(): Promise<void> {
  const id = caseId.value;
  if (id === null) {
    errorMsg.value = "缺少案件 ID";
    return;
  }
  savingProfile.value = true;
  errorMsg.value = "";
  try {
    const res = await CaseAPI.updateCase(id, {
      name: profileForm.name.trim(),
      phone: profileForm.phone.trim(),
      wechat: profileForm.wechat.trim(),
      email: profileForm.email.trim(),
      source: profileForm.source.trim(),
      current_company: profileForm.current_company.trim(),
      current_title: profileForm.current_title.trim(),
      expected_salary: profileForm.expected_salary.trim(),
      intention: profileForm.intention === "" ? null : Number(profileForm.intention),
      tags: profileForm.tags.trim(),
      notes: profileForm.notes.trim(),
    });
    caseInfo.value = res.data.data;
    ElMessage.success("档案已保存");
  } catch (err) {
    errorMsg.value = readableError(err, "档案保存失败");
  } finally {
    savingProfile.value = false;
  }
}

/** 上传简历（上传后 AI 自动抽取，结果落在「待确认」区） */
async function submitUpload(): Promise<void> {
  const id = caseId.value;
  const file = fileInput.value?.files?.[0];
  if (id === null) {
    errorMsg.value = "缺少案件 ID";
    return;
  }
  if (!file) {
    errorMsg.value = "请选择要上传的简历文件";
    return;
  }
  uploading.value = true;
  errorMsg.value = "";
  try {
    const form = new FormData();
    form.append("file", file);
    form.append("case_id", String(id));
    await ResumeAPI.uploadResume(form);
    ElMessage.success("简历已上传");
    if (fileInput.value) fileInput.value.value = "";
    await loadResumes();
  } catch (err) {
    errorMsg.value = readableError(err, "简历上传失败");
  } finally {
    uploading.value = false;
  }
}

async function loadResumes(): Promise<void> {
  const id = caseId.value;
  if (id === null) return;
  try {
    const res = await ResumeAPI.listResume({ page_no: 1, page_size: 50, case_id: id });
    resumes.value = res?.data?.data?.items ?? [];
  } catch (err) {
    errorMsg.value = readableError(err, "简历列表加载失败");
  }
}

/** 抽取失败时手动重抽 */
async function reextract(item: ResumeTable): Promise<void> {
  if (item.id === undefined) return;
  reextractingResumeId.value = item.id;
  errorMsg.value = "";
  try {
    await ResumeAPI.extractResume(item.id);
    ElMessage.success("已重新抽取");
    await loadResumes();
  } catch (err) {
    errorMsg.value = readableError(err, "重新抽取失败");
  } finally {
    reextractingResumeId.value = null;
  }
}

/**
 * 把 AI 抽取结果应用到档案
 *
 * **走后端专门端点**：映射口径（哪些字段、从哪儿取）在后端，
 * 前端不自己拼字段去改档案（N2：不猜、不越权）。
 */
async function applyProfile(item: ResumeTable): Promise<void> {
  const id = caseId.value;
  if (id === null || item.id === undefined) return;
  errorMsg.value = "";
  try {
    const res = await CaseAPI.applyProfile({ case_id: id, resume_id: item.id });
    caseInfo.value = res.data.data;
    fillProfileForm(caseInfo.value);
    ElMessage.success("已应用到档案（只填空位）");
  } catch (err) {
    errorMsg.value = readableError(err, "应用到档案失败");
  }
}

/** 开始诊断（针对某一份简历） */
async function runDiagnosis(item: ResumeTable): Promise<void> {
  const id = caseId.value;
  if (id === null || item.id === undefined) return;
  runningResumeId.value = item.id;
  errorMsg.value = "";
  try {
    const res = await DiagnosisAPI.runDiagnosis({ case_id: id, resume_id: item.id });
    const report = res.data.data;
    ElMessage.success("诊断完成");
    await router.push({ path: "/coach/diagnosis", query: { id: String(report.id) } });
  } catch (err) {
    errorMsg.value = readableError(err, "诊断启动失败");
  } finally {
    runningResumeId.value = null;
  }
}

/**
 * 诊断**本轮聊天记录**（call 场景）
 *
 * 与「开始诊断（简历）」分开：诊断的是这一轮的沟通记录 → 报告 `scene=call`、
 * 绑 `round_id`、**不绑简历** → 落地后跳「诊断工作台」看漏洞卡（复用既有页面，不另造一套渲染）。
 */
async function diagnoseRoundChat(round: CaseRound): Promise<void> {
  const id = caseId.value;
  if (id === null || round.id === undefined) return;
  chatDiagnosingRoundId.value = round.id;
  errorMsg.value = "";
  try {
    const res = await DiagnosisAPI.diagnoseChat({ case_id: id, round_id: round.id });
    const report = res.data.data;
    ElMessage.success("聊天记录诊断完成");
    await router.push({ path: "/coach/diagnosis", query: { id: String(report.id) } });
  } catch (err) {
    errorMsg.value = readableError(err, "聊天记录诊断失败");
  } finally {
    chatDiagnosingRoundId.value = null;
  }
}

/**
 * AI 判定面试结果 —— **只拿建议，一条都不落库**
 *
 * 建议本身也要落库才敢信，所以前端把它放在「确认」前面：
 * 顾问看到判定 / 理由 / 依据后，可以改判定取值、再写确认理由，最后才点「确认并落库」。
 */
async function judgeVerdict(): Promise<void> {
  const id = caseId.value;
  const roundId = effectiveVerdictRoundId.value;
  if (id === null) return;
  if (roundId === null) {
    errorMsg.value = "没有可判定的轮次（该案件还没有沟通记录）";
    return;
  }
  verdictJudging.value = true;
  errorMsg.value = "";
  try {
    const res = await VerdictAPI.judge({ case_id: id, round_id: roundId });
    const suggestion = res.data.data;
    verdictSuggestion.value = suggestion;
    verdictValue.value = (suggestion.verdict ?? "uncertain") as VerdictValue;
    // 确认理由**默认带 AI 的理由**（顾问可改）—— 后端要求 reason 非空白
    verdictReason.value = suggestion.reason ?? "";
  } catch (err) {
    errorMsg.value = readableError(err, "面试结果判定失败");
  } finally {
    verdictJudging.value = false;
  }
}

/** 顾问确认判定 → 落库（写轮次小结 + 轮次转「已复盘」+ 阶段流转 + 判定事件） */
async function confirmVerdict(): Promise<void> {
  const id = caseId.value;
  const roundId = effectiveVerdictRoundId.value;
  const reason = verdictReason.value.trim();
  if (id === null || roundId === null) return;
  if (!reason) {
    errorMsg.value = "确认理由不能为空（这是治理记录：为什么判成这个结论）";
    return;
  }
  verdictConfirming.value = true;
  errorMsg.value = "";
  try {
    await VerdictAPI.confirm({
      case_id: id,
      round_id: roundId,
      verdict: verdictValue.value,
      reason,
    });
    ElMessage.success("判定已确认（结论已写入轮次小结）");
    verdictSuggestion.value = null;
    verdictReason.value = "";
    await loadDetail();
  } catch (err) {
    errorMsg.value = readableError(err, "判定确认失败");
  } finally {
    verdictConfirming.value = false;
  }
}

/** 选判定针对哪一轮（默认「最新一轮有沟通记录的轮次」） */
function selectVerdictRound(event: Event): void {
  const target = event.target as HTMLSelectElement;
  const parsed = Number(target.value);
  verdictRoundId.value = Number.isFinite(parsed) && parsed > 0 ? parsed : null;
}

/** 新建一轮沟通 */
async function createRound(): Promise<void> {
  const id = caseId.value;
  if (id === null) return;
  creatingRound.value = true;
  errorMsg.value = "";
  try {
    await CaseAPI.createRound({ case_id: id, goal: communicationForm.goal.trim() || undefined });
    ElMessage.success("已新建一轮沟通");
    await loadDetail();
  } catch (err) {
    errorMsg.value = readableError(err, "新建轮次失败");
  } finally {
    creatingRound.value = false;
  }
}

/** 流转轮次状态 */
async function changeRoundStatus(round: CaseRound, event: Event): Promise<void> {
  const select = event.target as HTMLSelectElement;
  const target = Number(select.value);
  if (round.id === undefined || !Number.isFinite(target)) return;
  errorMsg.value = "";
  try {
    await CaseAPI.updateRoundStatus(round.id, { status: target });
    ElMessage.success("轮次状态已更新");
    await loadDetail();
  } catch (err) {
    errorMsg.value = readableError(err, "轮次状态流转失败");
  }
}

/** 录入沟通记录 */
async function submitCommunication(): Promise<void> {
  const id = caseId.value;
  if (id === null) return;
  submittingCommunication.value = true;
  errorMsg.value = "";
  try {
    await CaseAPI.createCommunication({
      case_id: id,
      // 归属哪一轮：默认最新一轮，用户可改 —— 不传就落「未归轮次」，
      // 档案页按轮次看会**看不到这条**（实测缺陷）。
      round_id: communicationRoundId.value ?? undefined,
      kind: 0,
      goal: communicationForm.goal.trim(),
      discussed: communicationForm.discussed.trim(),
      concerns: communicationForm.concerns.trim(),
      outcome: communicationForm.outcome.trim(),
      next_action: communicationForm.next_action.trim(),
    });
    ElMessage.success("沟通记录已录入");
    communicationForm.goal = "";
    communicationForm.discussed = "";
    communicationForm.concerns = "";
    communicationForm.outcome = "";
    communicationForm.next_action = "";
    await loadDetail();
  } catch (err) {
    errorMsg.value = readableError(err, "沟通记录录入失败");
  } finally {
    submittingCommunication.value = false;
  }
}

/**
 * 推进阶段
 *
 * 只提交后端给的合法去向（下拉框里就没有别的选项）。
 */
async function advanceStage(event: Event): Promise<void> {
  const select = event.target as HTMLSelectElement;
  const raw = select.value;
  const target = Number(raw);
  const id = caseId.value;
  if (id === null || !raw || !Number.isFinite(target)) return;
  // 复位：同一个目标不重复提交（浏览器不刷新，select 保持原值）
  select.value = "";
  errorMsg.value = "";
  try {
    const res = await CaseAPI.updateCaseStage(id, { stage: target });
    caseInfo.value = res.data.data;
    ElMessage.success(`阶段已流转到「${stageText(caseInfo.value?.stage)}」`);
  } catch (err) {
    errorMsg.value = readableError(err, "阶段流转失败");
  }
}

/**
 * 生成沟通提纲（沟通前准备）
 *
 * **不传 round_id** → 后端自动开一轮；生成成功后刷新时间轴与轮次
 * （提纲自带一条 ``callprep.generated`` 事件，且落在新轮次上）。
 *
 * 提纲正文**原样展示**：后端给什么就显示什么，页面不解析、不改写。
 */
async function generateCallPrep(): Promise<void> {
  const id = caseId.value;
  if (id === null) {
    prepError.value = "缺少案件 ID";
    return;
  }
  prepLoading.value = true;
  prepError.value = "";
  try {
    const resp = await CaseAPI.generateCallPrep({ case_id: id });
    callPrep.value = resp.data.data;
    await loadDetail();
  } catch (err) {
    prepError.value = readableError(err, "生成沟通提纲失败");
  } finally {
    prepLoading.value = false;
  }
}

onMounted(() => {
  void loadDetail();
});

/**
 * 案件 ID 变了就**重新加载**。
 *
 * **为什么不能只靠 `onMounted`**：KeepAlive 的缓存键是**叶子路由 path**（`detail`），
 * query 变化**不新建实例**（见 `layouts/fa-page-content/index.vue::routeViewCacheKey`）→
 * 从 A 案件的详情页切到 B 案件的详情页（列表 → 详情 → 回列表 → 详情，或浏览器前进/后退）时，
 * 组件**不会重新挂载** → `onMounted` 里的加载不会再跑 →
 * 页面停在 **A 案件**的阶段 / 轮次 / 每轮沟通内容 / 时间轴上，而 URL 写的是 B
 * → **静默错看另一个候选人档案**（顾问会以为自己看的是 B）。
 *
 * **null 不加载**：null = 当前路由已经不是本页了（跳去诊断工作台等），
 * 那时 `?id=` 是**别的实体 id** → 拿它查案件只会得到一片「案件不存在或无权查看」。
 */
watch(
  () => caseId.value,
  (next) => {
    if (next === null) return;
    void loadDetail();
  },
);
</script>
