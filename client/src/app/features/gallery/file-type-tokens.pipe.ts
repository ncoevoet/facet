import { Pipe, PipeTransform } from '@angular/core';
import { fileTypeTokens } from './gallery-filters.util';

/** A `file_type` filter value as the option values of its select ('' -> []). */
@Pipe({ name: 'fileTypeTokens', pure: true })
export class FileTypeTokensPipe implements PipeTransform {
  transform(value: string | null | undefined): string[] {
    return fileTypeTokens(value);
  }
}
