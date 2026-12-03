export type DaySource = {
  title: string
  url: string
  license: string
}

export type DayPipeline = {
  version: string
  detector: string
  tracker: string
  reid: string
  fps_sampled: number
}

export type DayVideo = {
  src: string
  poster: string
  clock_start: string
  speed: number
}

export type DayMeta = {
  venue: string
  camera: string
  date: string
  open: string
  close: string
  timezone: string
  source: DaySource
  pipeline: DayPipeline
  seated_threshold_s: number
  video: DayVideo
  sample_day?: boolean
}

export type DaySummary = {
  entries: number
  exits: number
  unique_customers: number
  avg_visit_s: number
  median_visit_s: number
  avg_seated_s: number
  seated_share: number
  peak_hour: string
  peak_occupancy: number
  peak_occupancy_at: string
  table_utilization: number
}

export type HourlyStat = {
  hour: string
  entries: number
  exits: number
  avg_occupancy: number
  max_occupancy: number
}

export type OccupancyPoint = {
  t: string
  people: number
  seated: number
}

export type DayOccupancy = {
  bin_minutes: number
  series: OccupancyPoint[]
}

export type TableOccupancy = {
  id: string
  label: string
  seats: number
  utilization: number
  bins: number[]
}

export type DwellBin = {
  label: string
  min_s: number
  max_s: number | null
  seated: number
  not_seated: number
}

export type Visit = {
  id: string
  customer: string
  enter: string
  exit: string
  duration_s: number
  seated_s: number
  table: string | null
}

export type Day = {
  schema_version: 1
  meta: DayMeta
  summary: DaySummary
  hourly: HourlyStat[]
  occupancy: DayOccupancy
  tables: TableOccupancy[]
  dwell_histogram: DwellBin[]
  visits: Visit[]
}

export type LiveCounters = {
  inStore: number
  seated: number
  entriesSoFar: number
  tablesTaken: number
}
