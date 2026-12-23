import { Pipe, PipeTransform } from '@angular/core';
import { formatCaptureDate } from '../utils/date-format';

/** `date_taken | captureDate: locale()`: a capture timestamp as the viewer's language writes it
 *  (see `formatCaptureDate`). The language is an argument so the pipe stays pure and re-formats
 *  exactly when the value or the language changes. `withSeconds` adds `:ss` (a corrected time and its
 *  camera time, which a sub-minute correction would otherwise show as equal). */
@Pipe({ name: 'captureDate', standalone: true })
export class CaptureDatePipe implements PipeTransform {
  transform(value: string | null | undefined, language: string, withSeconds = false): string {
    return formatCaptureDate(value, language, withSeconds);
  }
}
