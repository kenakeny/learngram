import { fetchFeed, fetchTopics } from "@/lib/api";
import type { FeedResponse, SortMode, TopicCount } from "@/lib/types";
import { TopicTabs } from "@/components/topic-tabs";

const VALID_SORTS = new Set<SortMode>(["ranked", "recent", "random"]);

function parseSort(raw?: string): SortMode {
  return raw && VALID_SORTS.has(raw as SortMode) ? (raw as SortMode) : "ranked";
}

export default async function Home({
  searchParams,
}: {
  searchParams: Promise<{ topic?: string; persona?: string; sort?: string }>;
}) {
  const sp = await searchParams;
  const topic = sp.topic?.trim() || null;
  const persona = sp.persona?.trim() || null;
  const sort = parseSort(sp.sort);

  let initialFeed: FeedResponse = {
    items: [],
    next_offset: null,
    has_more: false,
    total: 0,
  };
  let initialTopics: TopicCount[] = [];
  let apiError = false;

  const [feedResult, topicsResult] = await Promise.allSettled([
    fetchFeed({ limit: 20, offset: 0, sort, topic, persona }),
    fetchTopics(),
  ]);

  if (feedResult.status === "fulfilled") {
    initialFeed = feedResult.value;
  } else {
    apiError = true;
  }

  if (topicsResult.status === "fulfilled") {
    initialTopics = topicsResult.value;
  }

  return (
    <TopicTabs
      initialFeed={initialFeed}
      initialTopics={initialTopics}
      initialTopic={topic}
      initialPersona={persona}
      initialSort={sort}
      initialApiError={apiError}
    />
  );
}
