import { Pipe, PipeTransform } from '@angular/core';

/** The " (12)" behind a filter option; nothing for a count that is not known. */
@Pipe({ name: 'countSuffix' })
export class CountSuffixPipe implements PipeTransform {
  transform(count: number | null): string {
    return count === null ? '' : ` (${count})`;
  }
}
