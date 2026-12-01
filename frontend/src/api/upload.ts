import { ApiError, apiUrl, errorFrom, NETWORK_PROBLEM } from './client'
import { FilePreview } from './schemas'

// Choosing a file: check it in the browser first (type, size, empty), then send it to POST /api/preview with
// progress. The browser's own fetch can't report upload progress, so this one call uses XMLHttpRequest.

export const MAX_FILE_BYTES = 50 * 1024 * 1024
export const ALLOWED_EXTENSIONS = ['csv', 'xlsx', 'xls'] as const

function megabytes(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

// A problem the browser can see without sending anything, in words that name the file
export function fileProblem(file: File): string | null {
  const extension = file.name.includes('.') ? file.name.split('.').pop()!.toLowerCase() : ''
  if (!(ALLOWED_EXTENSIONS as readonly string[]).includes(extension)) {
    return `${file.name} isn't a spreadsheet. Strata reads CSV, XLSX and XLS files.`
  }
  if (file.size === 0) {
    return `${file.name} is empty.`
  }
  if (file.size > MAX_FILE_BYTES) {
    return `${file.name} is ${megabytes(file.size)}. Strata takes files up to 50 MB: remove columns or rows you don't need and try again.`
  }
  return null
}

// The server's answers, said about this file where that helps
function friendlier(error: ApiError, file: File): ApiError {
  if (error.status === 413) {
    return new ApiError(413, `${file.name} is too large. Strata takes files up to 50 MB.`)
  }
  if (error.message === 'The file is empty.') {
    return new ApiError(400, `${file.name} has no data in it.`)
  }
  return error
}

export function uploadForPreview(file: File, onProgress: (percent: number) => void): Promise<FilePreview> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', apiUrl('/api/preview'))
    request.responseType = 'json'
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(Math.round((event.loaded / event.total) * 100))
      }
    }
    request.onerror = () => reject(new ApiError(0, NETWORK_PROBLEM))
    request.onload = () => {
      const body: unknown = request.response
      if (request.status < 200 || request.status >= 300) {
        reject(friendlier(errorFrom(request.status, body), file))
        return
      }
      const parsed = FilePreview.safeParse(body)
      if (parsed.success) {
        resolve(parsed.data)
      } else {
        reject(new ApiError(request.status, 'Something went wrong on our side. Please try again in a moment.'))
      }
    }
    const form = new FormData()
    form.append('file', file)
    request.send(form)
  })
}
