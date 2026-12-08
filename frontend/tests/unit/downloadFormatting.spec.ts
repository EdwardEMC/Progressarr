import { describe, expect, it } from 'vitest'

import { formatBytes, formatStatus, getStatusClass } from '../../src/shared/downloadFormatting'
import type { DownloadStatus } from '../../src/api/downloads'

describe('formatBytes', () => {
  it.each([
    [null, '0 B'],
    [undefined, '0 B'],
    [0, '0 B'],
    [-5, '0 B'],
    [1, '1.0 B'],
    [1023, '1023.0 B'],
    [1024, '1.0 KB'],
    [1536, '1.5 KB'],
    [1024 ** 2, '1.0 MB'],
    [5.25 * 1024 ** 3, '5.3 GB'],
    [2 * 1024 ** 4, '2.0 TB'],
    // Anything bigger stays in terabytes.
    [3 * 1024 ** 5, '3072.0 TB'],
  ])('formats %s as %s', (bytes, expected) => {
    expect(formatBytes(bytes)).toBe(expected)
  })
})

describe('formatStatus', () => {
  it.each<[DownloadStatus, string]>([
    ['downloading', 'Downloading'],
    ['import_pending', 'Import Pending'],
    ['completed', 'Completed'],
    ['failed', 'Failed'],
    ['unknown', 'Waiting'],
  ])('labels %s as %s', (status, label) => {
    expect(formatStatus(status)).toBe(label)
  })
})

describe('getStatusClass', () => {
  it('gives every status its own colour', () => {
    const statuses: DownloadStatus[] = [
      'downloading',
      'import_pending',
      'completed',
      'failed',
      'unknown',
    ]

    const classes = statuses.map(getStatusClass)

    expect(new Set(classes).size).toBe(statuses.length)
    expect(getStatusClass('failed')).toContain('red')
    expect(getStatusClass('completed')).toContain('green')
  })
})
