/**
 * Re-exports and aliases for generated NSwag client types.
 * Single source of truth is src/api/client.ts.
 */
import type {
  AuthChallengeCreateResponse,
  AuthChallengeStatusResponse,
  AuthLogoutResponse,
  AuthStatusResponse,
  CreateRunRequest,
  IssueSchema,
  IssueSchemaStatus,
  IssueSchemaType,
  IssueSchemaPriority,
  MilestoneSchema,
  MilestoneSchemaStatus,
  PipelinesListResponse,
  ResumeRunRequest,
  RiskSchema,
  RiskSchemaSeverity,
  RiskSchemaStatus,
  RunStageSchema,
  RunSummarySchema,
  SpikeSchema,
  SpikeSchemaStatus,
  SessionSchema,
  DecisionSchema,
  KBArticleSchema,
  DashboardMetricsSchema,
  FullDashboardDataSchema,
  SearchResultItem,
  SearchResponse,
  KBGraphSchema,
  KBGraphNode,
  KBGraphEdge,
  TelegramWidgetAuthRequest,
} from './api/client';

export type Issue = IssueSchema;
export type IssueStatus = IssueSchemaStatus;
export type IssueType = IssueSchemaType;
export type IssuePriority = IssueSchemaPriority;

export type Milestone = MilestoneSchema;
export type MilestoneStatus = MilestoneSchemaStatus;

export type Risk = RiskSchema;
export type RiskSeverity = RiskSchemaSeverity;
export type RiskStatus = RiskSchemaStatus;

export type Spike = SpikeSchema;
export type SpikeStatus = SpikeSchemaStatus;

export type Session = SessionSchema;
export type Decision = DecisionSchema;
export type KBArticle = KBArticleSchema;
export type DashboardMetrics = DashboardMetricsSchema;
export type FullDashboardData = FullDashboardDataSchema;

export interface RunStageEventPayload {
  schema?: number;
  seq?: number;
  kind?: string;
  role?: string | null;
  runtime?: string | null;
  stage_id?: string | null;
  turn_id?: string | null;
  item_id?: string | null;
  data?: Record<string, unknown>;
  event?: string;
  id?: string;
  target?: string;
  status?: string;
  detail?: string;
  reason?: string;
  attempt?: number;
  duration_ms?: number;
}

export interface RunStatusEventPayload {
  run_id?: string | null;
  status?: string;
  current_stage?: string | null;
  stages?: RunStageSchema[];
  reason?: string | null;
}

export type {
  AuthChallengeCreateResponse,
  AuthChallengeStatusResponse,
  AuthLogoutResponse,
  AuthStatusResponse,
  CreateRunRequest,
  PipelinesListResponse,
  ResumeRunRequest,
  RunStageSchema,
  RunSummarySchema,
  SearchResultItem,
  SearchResponse,
  KBGraphSchema,
  KBGraphNode,
  KBGraphEdge,
  TelegramWidgetAuthRequest,
};
