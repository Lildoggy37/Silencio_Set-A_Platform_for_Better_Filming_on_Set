import type { HttpClient } from './http'
import type { Page } from './crews'
import { createCastingClient } from './casting'
import { createSourceReviewClient } from './sourceReviews'
import type { DianeResult } from './diane'
export type CreativeKind = 'breakdowns' | 'storyboards'
export type SceneCharacter = { name: string }
export type SceneResourceNeed = { resource_type: 'equipment' | 'prop' | 'location' | 'consumable'; name: string; quantity: number; unit: string; resource_id: string | null }
export type CreativeItem = { id?: string; scene_id?: string; scene_number?: string; location_text?: string; time_of_day?: string; source_start?: number; source_end?: number; production_note?: string | null; characters?: SceneCharacter[]; resource_needs?: SceneResourceNeed[]; shot_number?: string; shot_size?: string; visual_content?: string; camera_movement?: string | null; dialogue_sound?: string | null; duration_seconds?: number | null; sort_order?: number }
export type Creative = { created_by?: string | null; id: string; kind: CreativeKind; source_id: string; version_no: number; review_status: 'draft' | 'pending_review' | 'confirmed' | 'rejected'; lock_version: number; reviewed_by: string | null; reviewed_at: string | null; items: CreativeItem[] }
export type CreativeSummary = Omit<Creative, 'items'>
export type CreativeGeneration = { kind: CreativeKind; source_id: string; items: CreativeItem[]; run: DianeResult; basis?: {
  scene_number: string | null; characters: string[]; resource_needs: SceneResourceNeed[];
  resource_conditions_status: string; missing_resource_count: number;
  conditions_changed: boolean;
  source_start?: number; source_end?: number; selected_paragraph_count?: number; unreferenced_paragraphs?: number[];
  resource_conditions: { name: string; type: string; status: string; registered_quantity: number; unit: string;
    description: string | null; shooting_constraints: string | null }[];
} }
export type CreativeReview = { id: string; decision: string; review_note: string | null; reviewed_at: string; reviewed_lock_version: number; content_snapshot: Creative }
export function createCreativeClient(http: HttpClient) {
  const base = (crew: string, kind: CreativeKind) => `/crews/${crew}/${kind}`
  return {
    async generate(crew: string, kind: CreativeKind, body: { source_id: string; requirements: string; source_start: number; source_end: number }) {
      const csrf = await http.prepareCsrf()
      return await http.request(`${base(crew, kind)}/generate`, {
        method: 'POST', body, csrf, timeoutMs: 130000,
      }) as CreativeGeneration
    },
    ...createCastingClient(http),
    ...createSourceReviewClient(http),
    list: (crew: string, kind: CreativeKind, source: string, page: number, signal?: AbortSignal) => http.request(`${base(crew, kind)}?source_id=${source}&page=${page}&page_size=20`, { signal }) as Promise<Page<CreativeSummary>>,
    get: (crew: string, kind: CreativeKind, id: string) => http.request(`${base(crew, kind)}/${id}`) as Promise<Creative>,
    reviews: (crew: string, kind: CreativeKind, id: string, page: number) => http.request(`${base(crew, kind)}/${id}/reviews?page=${page}&page_size=20`) as Promise<Page<CreativeReview>>,
    write: (crew: string, kind: CreativeKind, action: string, id: string | null, body: Record<string, unknown>, key: string) => http.mutate(
      `${base(crew, kind)}${action === 'create_with_content' ? '/drafts' : action === 'create' ? '' : `/${id}${action === 'save' ? '' : action === 'review' ? '/reviews' : `/${action}`}`}`,
      body, action === 'save' ? 'PUT' : 'POST', ['create', 'create_with_content'].includes(action) ? [201] : [200], key) as Promise<Creative>,
  }
}
export type CreativeClient = ReturnType<typeof createCreativeClient>
