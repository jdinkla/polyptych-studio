export interface Pipeline {
  name: string;
  subcommand: string;
  label: string;
  default_provider: string;
  supports_variants: boolean;
  description: string;
}

export interface ImagePreset {
  name: string;
  settings: Record<string, string | number>;
}

export interface PipelinePreset {
  name: string;
  settings: Record<string, unknown>;
}

export interface Style {
  name: string;
  category: string;
  path: string;
  thumbnail: string | null;
}

export interface Options {
  pipelines: Pipeline[];
  imagePresets: ImagePreset[];
  pipelinePresets: Record<string, PipelinePreset[]>;
  styles: Style[];
  providers: string[];
  aspectRatios: string[];
  qualities: string[];
  outputFormats: string[];
  sizes: string[];
}

export interface JobConfig {
  pipeline: string;
  imagePreset?: string | null;
  pipelinePreset?: string | null;
  provider?: string | null;
  size?: string | null;
  aspectRatio?: string | null;
  quality?: string | null;
  outputFormat?: string | null;
  compression?: number | null;
  imageModel?: string | null;
  style?: string | null;
  variants?: number | null;
}

export type JobStatus = "queued" | "running" | "done" | "error" | "cancelled";

export interface JobSummary {
  id: string;
  pipeline: string;
  status: JobStatus;
  source_name: string;
  created_at: string;
  error: string | null;
  returncode: number | null;
}

export interface GeneratedImage {
  name: string;
  url: string;
  prompt: string | null;
}

export interface JobDetail extends JobSummary {
  config: JobConfig;
  manifest: Record<string, unknown> | null;
  images: GeneratedImage[];
  command: string[];
}
