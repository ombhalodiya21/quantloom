'use client'

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { ArrowRight, CheckCircle2, GraduationCap } from 'lucide-react'
import { fetchLearnCourses } from '@/lib/api'
import type { LearnCourse } from '@/lib/types'

export default function LearningHubPage() {
  const [courses, setCourses] = useState<LearnCourse[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    void fetchLearnCourses()
      .then(setCourses)
      .catch((err) => setError(err instanceof Error ? err.message : 'Unable to load courses.'))
      .finally(() => setLoading(false))
  }, [])

  return (
    <div className="mx-auto max-w-[1440px] space-y-8 px-4 py-10 sm:px-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-[var(--accent-emerald)]">
            QuantLoom Academy
          </p>
          <h1 className="mt-1 flex items-center gap-2 text-3xl font-bold tracking-tight">
            <GraduationCap className="h-7 w-7 text-[var(--accent-blue)]" />
            Structured Quantitative Learning Tracks
          </h1>
          <p className="mt-1 max-w-2xl text-sm text-[var(--text-muted)]">
            Practical engineering courses pairing zero-lookahead architecture, anti-overfitting validation, and live Binance / Kotak Neo production deployment.
          </p>
        </div>
        <div className="flex gap-2">
          <Link
            href="/docs"
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium hover:border-[var(--accent-blue)]"
          >
            Documentation
          </Link>
          <Link
            href="/samples"
            className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3.5 py-2 text-xs font-medium hover:border-[var(--accent-emerald)]"
          >
            21 Sample Strategies
          </Link>
        </div>
      </header>

      {error && (
        <div className="rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
          {error}
        </div>
      )}

      {loading ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Loading courses…
        </div>
      ) : (
        <section className="grid gap-6 md:grid-cols-3">
          {courses.map((course) => {
            const pct =
              course.total_count > 0
                ? Math.round((course.completed_count / course.total_count) * 100)
                : 0
            return (
              <article
                key={course.slug}
                className="flex flex-col justify-between rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6"
              >
                <div>
                  <div className="flex items-center justify-between font-mono text-[11px]">
                    <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2 py-0.5 text-[var(--accent-blue)]">
                      {course.level}
                    </span>
                    <span className="tabular-nums text-[var(--text-muted)]">{course.duration}</span>
                  </div>
                  <h2 className="mt-3 text-xl font-semibold">{course.title}</h2>
                  <p className="mt-2 text-sm leading-relaxed text-[var(--text-muted)]">
                    {course.summary}
                  </p>

                  <div className="mt-4 space-y-1.5">
                    {course.lessons.map((lesson) => (
                      <div
                        key={lesson.slug}
                        className="flex items-center gap-2 text-xs text-[var(--text-muted)]"
                      >
                        <CheckCircle2
                          className={`h-3.5 w-3.5 shrink-0 ${
                            lesson.completed
                              ? 'text-[var(--accent-emerald)]'
                              : 'text-[var(--border-subtle)]'
                          }`}
                        />
                        <span className="line-clamp-1">{lesson.title}</span>
                      </div>
                    ))}
                  </div>
                </div>

                <div className="mt-6 space-y-3 border-t border-[var(--border-subtle)] pt-4">
                  <div className="flex items-center justify-between font-mono text-[11px] tabular-nums">
                    <span className="text-[var(--text-muted)]">Progress</span>
                    <span className="font-semibold text-[var(--accent-emerald)]">
                      {course.completed_count}/{course.total_count} ({pct}%)
                    </span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded bg-[var(--bg-elevated)]">
                    <div
                      className="h-full bg-[var(--accent-emerald)] transition-all"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                  <Link
                    href={`/learn/${course.slug}`}
                    className="inline-flex w-full items-center justify-center gap-1.5 rounded-md bg-[var(--accent-blue)] px-4 py-2 text-xs font-semibold text-white hover:opacity-90"
                  >
                    Open Course
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </article>
            )
          })}
        </section>
      )}
    </div>
  )
}
