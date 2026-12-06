'use client'

import Link from 'next/link'
import { useParams } from 'next/navigation'
import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, BookOpen, CheckCircle2, Circle, Code2 } from 'lucide-react'
import { fetchLearnCourses, toggleLearnLessonProgress } from '@/lib/api'
import type { LearnCourse } from '@/lib/types'

export default function CourseDetailPage() {
  const params = useParams<{ courseSlug: string }>()
  const courseSlug = String(params?.courseSlug || '')

  const [course, setCourse] = useState<LearnCourse | null>(null)
  const [loading, setLoading] = useState(true)
  const [busyLesson, setBusyLesson] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const loadCourse = useCallback(async () => {
    setLoading(true)
    try {
      const list = await fetchLearnCourses()
      setCourse(list.find((c) => c.slug === courseSlug) || null)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load course.')
    } finally {
      setLoading(false)
    }
  }, [courseSlug])

  useEffect(() => {
    void loadCourse()
  }, [loadCourse])

  async function handleToggle(lessonSlug: string, currentCompleted: boolean) {
    if (!course) return
    setBusyLesson(lessonSlug)
    setError(null)
    try {
      await toggleLearnLessonProgress({
        course_slug: course.slug,
        lesson_slug: lessonSlug,
        completed: !currentCompleted,
      })
      await loadCourse()
    } catch (err) {
      setError(
        err instanceof Error
          ? `${err.message} (Sign in at /login to save persistent lesson progress.)`
          : 'Unable to update progress.',
      )
    } finally {
      setBusyLesson(null)
    }
  }

  return (
    <div className="mx-auto max-w-[1080px] space-y-6 px-4 py-10 sm:px-8">
      <Link
        href="/learn"
        className="inline-flex items-center gap-1.5 text-xs text-[var(--text-muted)] hover:text-[var(--accent-blue)]"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to Learning Tracks
      </Link>

      {error && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--accent-amber)] bg-[var(--bg-surface)] px-4 py-3 text-xs text-[var(--accent-amber)]">
          <span>{error}</span>
          <Link href="/login" className="font-semibold underline">
            Sign in →
          </Link>
        </div>
      )}

      {loading ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Loading course syllabus…
        </div>
      ) : !course ? (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-10 text-center text-sm text-[var(--text-muted)]">
          Course not found.
        </div>
      ) : (
        <>
          <header className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-xs">
              <span className="rounded border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-2.5 py-0.5 text-[var(--accent-blue)]">
                {course.level}
              </span>
              <span className="tabular-nums text-[var(--accent-emerald)]">
                {course.completed_count}/{course.total_count} lessons completed • {course.duration}
              </span>
            </div>
            <h1 className="mt-3 text-2xl font-bold">{course.title}</h1>
            <p className="mt-2 text-sm text-[var(--text-muted)]">{course.summary}</p>
          </header>

          <section className="space-y-4">
            {course.lessons.map((lesson) => (
              <article
                key={lesson.slug}
                className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <h2 className="text-lg font-semibold">{lesson.title}</h2>
                      <span className="font-mono text-[11px] tabular-nums text-[var(--text-muted)]">
                        {lesson.duration}
                      </span>
                    </div>
                    <p className="mt-1.5 text-sm text-[var(--text-muted)]">{lesson.summary}</p>
                  </div>

                  <button
                    type="button"
                    disabled={busyLesson === lesson.slug}
                    onClick={() => void handleToggle(lesson.slug, lesson.completed)}
                    className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                      lesson.completed
                        ? 'bg-[color-mix(in_srgb,var(--accent-emerald)_18%,transparent)] text-[var(--accent-emerald)]'
                        : 'border border-[var(--border-subtle)] bg-[var(--bg-canvas)] text-[var(--text-primary)] hover:border-[var(--accent-emerald)]'
                    }`}
                  >
                    {lesson.completed ? (
                      <CheckCircle2 className="h-3.5 w-3.5" />
                    ) : (
                      <Circle className="h-3.5 w-3.5" />
                    )}
                    {lesson.completed ? 'Completed' : 'Mark Complete'}
                  </button>
                </div>

                <ul className="mt-4 space-y-1.5 border-t border-[var(--border-subtle)] pt-3 text-xs text-[var(--text-muted)]">
                  {lesson.takeaways.map((point) => (
                    <li key={point} className="flex gap-2">
                      <span className="text-[var(--accent-blue)]">•</span>
                      <span>{point}</span>
                    </li>
                  ))}
                </ul>

                <div className="mt-4 flex flex-wrap gap-2">
                  <Link
                    href={`/docs/${lesson.doc_slug}`}
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium hover:border-[var(--accent-blue)]"
                  >
                    <BookOpen className="h-3.5 w-3.5" />
                    Read Documentation
                  </Link>
                  <Link
                    href="/samples"
                    className="inline-flex items-center gap-1 rounded border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-1.5 text-xs font-medium hover:border-[var(--accent-emerald)]"
                  >
                    <Code2 className="h-3.5 w-3.5" />
                    Open Related Sample ({lesson.sample_slug})
                  </Link>
                </div>
              </article>
            ))}
          </section>
        </>
      )}
    </div>
  )
}
