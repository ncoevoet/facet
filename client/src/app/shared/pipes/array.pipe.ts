import { Pipe, PipeTransform } from '@angular/core';

@Pipe({ name: 'includes', standalone: true, pure: true })
export class IncludesPipe implements PipeTransform {
  transform(array: readonly unknown[], item: unknown): boolean {
    return array.includes(item);
  }
}

/** A comma-separated filter value as its list of non-empty tokens ('' -> []). */
@Pipe({ name: 'splitCsv', standalone: true, pure: true })
export class SplitCsvPipe implements PipeTransform {
  transform(value: string | null | undefined): string[] {
    return (value ?? '').split(',').filter(Boolean);
  }
}

@Pipe({ name: 'indexOf', standalone: true, pure: true })
export class IndexOfPipe implements PipeTransform {
  transform(array: readonly unknown[], item: unknown): number {
    return array.indexOf(item);
  }
}
