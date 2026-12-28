import {
  Component, OnInit, OnDestroy, inject, signal, effect, computed, viewChild, ElementRef,
  ChangeDetectionStrategy
} from '@angular/core';
import { Router } from '@angular/router';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../../core/services/api.service';
import { I18nService } from '../../core/services/i18n.service';
import { PageHelpService } from '../../core/services/page-help.service';
import { MapFiltersService } from './map-filters.service';
import { MapSourcePreferences } from '../../core/services/map-source-preferences.service';
import { OpenFolderService } from '../../core/services/open-folder.service';
import { GalleryStore } from '../gallery/gallery.store';
import { registerPageContext } from '../../core/agent/page-context.service';
import { DateRangeFilterComponent } from '../../shared/components/date-range-filter/date-range-filter.component';
import { ControlPopoverComponent } from '../../shared/components/control-popover/control-popover.component';
import { FolderScopeChipComponent } from '../../shared/components/folder-scope-chip/folder-scope-chip.component';
import { TranslatePipe } from '../../shared/pipes/translate.pipe';
import * as L from 'leaflet';
import { createLeafletMap, setMapSource } from '../../shared/leaflet';
import { I18N, i18nKeys } from '../../core/i18n/keys';

interface MapCluster {
  preview_revision?: string | null;
  lat: number;
  lng: number;
  count: number;
  representative_path: string;
}

interface MapPhoto {
  preview_revision?: string | null;
  path: string;
  lat: number;
  lng: number;
  aggregate: number;
  filename: string;
  date_taken?: string;
  category?: string;
}

interface MapResponse {
  clusters?: MapCluster[];
  photos?: MapPhoto[];
}

/** Preserve both +180 and -180 GPS encodings at an inclusive viewport edge. */
function requestLongitude(lng: number, seam: 180 | -180): number {
  const wrapped = lng % 360;
  if (Math.abs(wrapped) === 180) return seam;
  if (wrapped < -180) return wrapped + 360;
  if (wrapped > 180) return wrapped - 360;
  return wrapped;
}


@Component({
  selector: 'app-map',
  standalone: true,
  imports: [MatIconModule, MatButtonModule, MatProgressSpinnerModule, DateRangeFilterComponent, ControlPopoverComponent, FolderScopeChipComponent, TranslatePipe],
  template: `
    <h1 class="sr-only">{{ I18N.map.title | translate }}</h1>
    <div class="relative h-full">
      <!-- 4rem on the left stay free for the zoom buttons, however long the folder name is -->
      <div class="absolute right-3 top-3 z-[1001] flex max-w-[calc(100%-4rem)] flex-wrap items-start justify-end gap-1">
        @if (openFolder.folder()) {
          <div class="flex min-w-0 self-center rounded-full shadow-md"><app-folder-scope-chip /></div>
        }
        @if (hasCustomTiles()) {
          <div class="rounded bg-[var(--mat-sys-surface-container)] shadow-md" data-map-source>
            <app-control-popover icon="layers" [label]="I18N.map.basemap | translate" [content]="basemapPanel" />
          </div>
        }
        <div class="relative rounded bg-[var(--mat-sys-surface-container)] shadow-md" data-map-dates>
          <app-control-popover icon="date_range" [label]="I18N.gallery.sidebar.date | translate" [content]="datesPanel" />
          @if (mapFilters.dateFrom() || mapFilters.dateTo()) {
            <span data-map-dates-dot aria-hidden="true" class="pointer-events-none absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-[var(--mat-sys-primary)]"></span>
          }
        </div>
      </div>
      <ng-template #basemapPanel>
        <div class="flex flex-col">
          <button mat-button class="!justify-start" (click)="mapSource.set('osm')" [attr.aria-pressed]="mapSource.source() === 'osm'">
            <mat-icon>{{ mapSource.source() === 'osm' ? 'check' : 'radio_button_unchecked' }}</mat-icon>{{ I18N.map.basemap_osm | translate }}
          </button>
          @if (hasCustomTiles()) {
            <button mat-button class="!justify-start" (click)="mapSource.set('custom')" [attr.aria-pressed]="mapSource.source() === 'custom'">
              <mat-icon>{{ mapSource.source() === 'custom' ? 'check' : 'radio_button_unchecked' }}</mat-icon>{{ I18N.map.basemap_custom | translate }}
            </button>
          }
        </div>
      </ng-template>
      <ng-template #datesPanel>
        <div class="flex flex-col gap-2">
          <app-date-range-filter [from]="mapFilters.dateFrom()" [to]="mapFilters.dateTo()"
            fromLabel="map.date_from" toLabel="map.date_to" fromClass="w-full" toClass="w-full"
            (fromChange)="mapFilters.dateFrom.set($event)" (toChange)="mapFilters.dateTo.set($event)" />
        </div>
      </ng-template>
      @if (loading()) {
        <div class="pointer-events-none absolute inset-0 flex items-center justify-center z-[1000] bg-black/20">
          <mat-spinner diameter="40" [attr.aria-label]="I18N.ui.labels.loading | translate" />
        </div>
      }
      <!-- Without this, an unreachable tile server is silent: the markers still
           draw, so the blank grey plane behind them reads as a bug in the map. -->
      @if (tileError()) {
        <div class="absolute top-2 left-1/2 -translate-x-1/2 z-[1001] flex items-center gap-2
                    max-w-[90%] px-3 py-2 rounded-lg shadow-lg text-sm
                    bg-[var(--mat-sys-error-container)] text-[var(--mat-sys-on-error-container)]"
             role="status">
          <mat-icon class="!text-base !w-4 !h-4 !leading-4 shrink-0">cloud_off</mat-icon>
          <span>{{ I18N.map.tiles_unavailable | translate }}</span>
          <button type="button" class="inline-flex items-center justify-center shrink-0 rounded-full p-0.5 hover:bg-black/20 transition-colors cursor-pointer"
                  (click)="dismissTileError()"
                  [attr.aria-label]="I18N.ui.buttons.dismiss | translate">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4">close</mat-icon>
          </button>
        </div>
      }
      @if (loadError()) {
        <div class="absolute bottom-4 left-1/2 -translate-x-1/2 z-[1001] flex items-center gap-2
                    max-w-[90%] px-3 py-2 rounded-lg shadow-lg text-sm
                    bg-[var(--mat-sys-error-container)] text-[var(--mat-sys-on-error-container)]"
             role="status" data-map-load-error>
          <mat-icon class="!text-base !w-4 !h-4 !leading-4 shrink-0">sync_problem</mat-icon>
          <span>{{ I18N.map.load_failed | translate }}</span>
          <button type="button" class="inline-flex items-center justify-center shrink-0 rounded-full p-0.5 hover:bg-black/20 transition-colors cursor-pointer"
                  (click)="dismissLoadError()"
                  [attr.aria-label]="I18N.ui.buttons.dismiss | translate">
            <mat-icon class="!text-base !w-4 !h-4 !leading-4">close</mat-icon>
          </button>
        </div>
      }
      @if (noGpsResults() && !tileError() && !loadError()) {
        <div class="absolute inset-0 flex items-center justify-center pointer-events-none z-[1000]">
          <div class="max-w-md mx-4 px-6 py-5 rounded-xl shadow-lg text-center
                      bg-[var(--mat-sys-surface-container)] text-[var(--mat-sys-on-surface)]">
            <mat-icon class="!text-4xl !w-10 !h-10 opacity-50 mb-2">location_off</mat-icon>
            <p class="font-medium">{{ (openFolder.folder() ? I18N.map.no_gps_folder_title : I18N.map.no_gps_title) | translate }}</p>
            <p class="text-sm text-[var(--mat-sys-on-surface-variant)] mt-2">{{ I18N.map.no_gps_hint | translate }}</p>
          </div>
        </div>
      }
      <div #mapContainer class="h-full w-full"></div>
    </div>
  `,
  // Leaflet requires ::ng-deep styles because its DOM is created outside Angular's
  // view encapsulation — className is set via Leaflet JS API (bindTooltip),
  // not Angular templates, so Tailwind utilities cannot be used here.
  styles: [`
    :host ::ng-deep .leaflet-container {
      height: 100%;
      width: 100%;
      font-family: inherit;
    }
    :host ::ng-deep .cluster-count-label {
      background: transparent !important;
      border: none !important;
      box-shadow: none !important;
      color: white;
      font-weight: bold;
      font-size: 0.75rem;
    }
  `],
  changeDetection: ChangeDetectionStrategy.Eager,
  host: { class: 'block h-full' },
})
export class MapComponent implements OnInit, OnDestroy {
  protected readonly I18N = i18nKeys();
  private readonly api = inject(ApiService);
  private readonly i18n = inject(I18nService);
  private readonly router = inject(Router);
  protected readonly mapFilters = inject(MapFiltersService);
  protected readonly mapSource = inject(MapSourcePreferences);
  protected readonly openFolder = inject(OpenFolderService);
  private readonly store = inject(GalleryStore);
  /** The custom-source switch is offered only when the operator configured one. */
  protected readonly hasCustomTiles = computed(() => this.mapSource.hasCustom(this.store.config()));
  private readonly pageHelp = inject(PageHelpService);
  private readonly mapContainer = viewChild.required<ElementRef<HTMLDivElement>>('mapContainer');

  constructor() {
    registerPageContext('map', () => ({ date_from: this.mapFilters.dateFrom(), date_to: this.mapFilters.dateTo(), ...this.openFolder.params() }));
    this.openFolder.sync();
    // A source switch swaps only the tile layer: zoom, centre and markers stay.
    // this.map is read untracked on purpose — the two signals re-run this.
    effect(() => {
      const tiles = this.mapSource.tiles(this.store.config());
      if (this.map) setMapSource(this.map, tiles, () => {
        if (!this.tileErrorDismissed) this.tileError.set(true);
      });
    });
    // Count again when the folder changes; the view stays where it is.
    effect(() => {
      this.openFolder.folder();
      if (this.map) {
        this.noGpsResults.set(false);
        this.checkForGeotaggedPhotos();
      }
    });
  }

  /**
   * Escape HTML special characters to prevent XSS in Leaflet popups.
   *
   * The textContent -> innerHTML round trip escapes `&`, `<` and `>`, but
   * quotes are syntactically inert inside a text node so the browser leaves
   * them alone. Every caller here interpolates the result into a
   * double-quoted HTML attribute (src="...", alt="...", data-photo-path="..."),
   * so an unescaped `"` in a filename/caption/tag would close the attribute
   * early and let the rest of the string inject a new one (e.g. an
   * onload handler). Encode both quote characters explicitly to close that gap.
   */
  private escapeHtml(text: string): string {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /** Translate a category key via i18n, falling back to title-cased name. */
  private translateCategory(name: string): string {
    const key = `category_names.${name}`;
    const translated = this.i18n.t(key);
    return translated === key ? name.replace(/_/g, ' ') : translated;
  }

  protected readonly loading = signal(false);
  /** Whether the tile server failed and the banner is showing. Dismissal sticks
   *  for the life of the view: every later pan would otherwise raise it again. */
  protected readonly tileError = signal(false);
  /** True when the library, or the open folder, has no geotagged photo at all, read from
   *  its count when the map opens and again when the folder is cleared. A viewport that merely holds no
   *  marker (an ocean, a narrow date window) never raises it: panning there is
   *  ordinary use. The card is pointer-transparent, so the map under it still
   *  pans and zooms. A failed count leaves it hidden. */
  protected readonly noGpsResults = signal(false);
  /** The map data request failed: markers may be stale or missing, which reads
   *  as a bug just like a tile outage. Cleared by the next successful load; a
   *  dismissal sticks until then (every pan refires a failing request). */
  protected readonly loadError = signal(false);
  private tileErrorDismissed = false;
  private loadErrorDismissed = false;

  protected dismissTileError(): void {
    this.tileErrorDismissed = true;
    this.tileError.set(false);
  }

  protected dismissLoadError(): void {
    this.loadErrorDismissed = true;
    this.loadError.set(false);
  }

  private map: L.Map | null = null;
  private markersLayer = L.layerGroup();
  private moveEndHandler: (() => void) | null = null;
  private initTimeout: ReturnType<typeof setTimeout> | null = null;
  private moveEndDebounce: ReturnType<typeof setTimeout> | null = null;
  private loadMarkersRequestId = 0;
  private countRequestId = 0;
  private initialViewChanged = false;

  // Reload markers when the date filters or the folder change
  private dateFilterEffect = effect(() => {
    this.mapFilters.dateFrom();
    this.mapFilters.dateTo();
    this.openFolder.folder();
    // Only reload if map is already initialized
    if (this.map) {
      this.loadMarkers();
    }
  });

  ngOnInit(): void {
    this.pageHelp.setDescription(I18N.map.help);
    // Defer map init to next tick so the container has dimensions
    this.initTimeout = setTimeout(() => {
      this.initTimeout = null;
      this.initMap();
    }, 0);
  }

  ngOnDestroy(): void {
    this.pageHelp.setDescription(null);
    if (this.initTimeout !== null) {
      clearTimeout(this.initTimeout);
    }
    if (this.moveEndDebounce !== null) {
      clearTimeout(this.moveEndDebounce);
    }
    if (this.map) {
      if (this.moveEndHandler) {
        this.map.off('moveend', this.moveEndHandler);
      }
      this.map.remove();
      this.map = null;
    }
  }

  private initMap(): void {
    const container = this.mapContainer().nativeElement;
    this.map = createLeafletMap(container, undefined, () => {
      if (!this.tileErrorDismissed) this.tileError.set(true);
    }, this.mapSource.tiles(this.store.config())).setView([0, 0], 2);

    this.markersLayer.addTo(this.map);

    this.moveEndHandler = () => {
      this.initialViewChanged = true;
      if (this.moveEndDebounce !== null) {
        clearTimeout(this.moveEndDebounce);
      }
      this.moveEndDebounce = setTimeout(() => {
        this.moveEndDebounce = null;
        this.loadMarkers();
      }, 300);
    };
    this.map.on('moveend', this.moveEndHandler);

    // Wait for the library extent so the first marker request uses that view.
    this.checkForGeotaggedPhotos();
  }

  private async checkForGeotaggedPhotos(): Promise<void> {
    const map = this.map;
    const requestId = ++this.countRequestId;
    const current = () => this.map === map && requestId === this.countRequestId;
    try {
      const data = await firstValueFrom(this.api.get<{ count: number; bounds?: [number, number, number, number] | null }>('/photos/map/count', this.openFolder.params()));
      if (!map || !current()) return;
      this.noGpsResults.set(data.count === 0);
      if (!this.initialViewChanged && data.bounds?.length === 4 && data.bounds.every(Number.isFinite)) {
        const [south, west, north, east] = data.bounds;
        map.fitBounds([[south, west], [north, east]], { padding: [32, 32], maxZoom: 12, animate: false });
        if (this.moveEndDebounce !== null) clearTimeout(this.moveEndDebounce);
        this.moveEndDebounce = null;
        this.loadMarkers();
      } else if (this.loadMarkersRequestId === 0 && this.moveEndDebounce === null) {
        this.loadMarkers();
      }
    } catch {
      if (current()) {
        this.noGpsResults.set(false);
        if (this.loadMarkersRequestId === 0 && this.moveEndDebounce === null) this.loadMarkers();
      }
    }
  }

  private async loadMarkers(): Promise<void> {
    if (!this.map) return;

    const requestId = ++this.loadMarkersRequestId;

    const bounds = this.map.getBounds();
    const zoom = this.map.getZoom();
    const { lat: south, lng: west } = bounds.getSouthWest();
    const { lat: north, lng: east } = bounds.getNorthEast();
    // Leaflet's viewport can span several copies of the world, but stored GPS
    // coordinates are canonical. Only a sub-world view should wrap into a
    // west > east interval (the API's antimeridian convention).
    const width = east - west;
    const coversWorld = width >= 360;
    const boundsStr = [
      south,
      coversWorld ? -180 : requestLongitude(west, 180),
      north,
      coversWorld ? 180 : requestLongitude(east, -180),
    ].join(',');
    // Leaflet does not wrap marker coordinates when projecting them to pixels.
    const centerLng = west + width / 2;
    const visibleLongitude = (lng: number) => lng + 360 * Math.round((centerLng - lng) / 360);

    this.loading.set(true);

    try {
      const params: Record<string, string | number> = { bounds: boundsStr, zoom, limit: 500, ...this.openFolder.params() };
      const dateFrom = this.mapFilters.dateFrom();
      const dateTo = this.mapFilters.dateTo();
      if (dateFrom) params['date_from'] = dateFrom;
      if (dateTo) params['date_to'] = dateTo;

      const data = await firstValueFrom(
        this.api.get<MapResponse>('/photos/map', params),
      );

      if (requestId !== this.loadMarkersRequestId || !this.map) return;

      this.loadError.set(false);
      this.loadErrorDismissed = false;
      this.markersLayer.clearLayers();

      if (data.clusters) {
        for (const cluster of data.clusters) {
          const radius = Math.min(40, Math.max(14, 10 + Math.log2(cluster.count) * 5));
          const marker = L.circleMarker([cluster.lat, visibleLongitude(cluster.lng)], {
            radius,
            fillColor: '#3b82f6',
            color: '#1d4ed8',
            weight: 2,
            opacity: 1,
            fillOpacity: 0.7,
          });

          // Count label via tooltip
          marker.bindTooltip(String(cluster.count), {
            permanent: true,
            direction: 'center',
            className: 'cluster-count-label',
          });

          if (cluster.representative_path) {
            const thumbUrl = this.escapeHtml(this.api.thumbnailUrl(cluster.representative_path, 160, cluster.preview_revision));
            const countLabel = this.escapeHtml(this.i18n.t(I18N.map.cluster_photos, { count: cluster.count }));
            marker.bindPopup(
              `<div style="text-align:center">` +
              `<img src="${thumbUrl}" alt="${countLabel}" style="max-width:150px;border-radius:6px;display:block;margin:0 auto" />` +
              `<div style="margin-top:4px;font-size:13px;font-weight:500">${countLabel}</div>` +
              `</div>`,
              { maxWidth: 200, minWidth: 160 },
            );
          }

          marker.addTo(this.markersLayer);
        }
      }

      if (data.photos) {
        for (const photo of data.photos) {
          const marker = L.marker([photo.lat, visibleLongitude(photo.lng)]);

          const thumbUrl = this.escapeHtml(this.api.thumbnailUrl(photo.path, 160, photo.preview_revision));
          const score = photo.aggregate != null ? photo.aggregate.toFixed(1) : '--';
          const scoreLabel = this.escapeHtml(this.i18n.t(I18N.map.score, { score }));
          marker.bindPopup(
            `<div style="text-align:center;cursor:pointer" data-photo-path="${this.escapeHtml(photo.path)}">` +
            `<img src="${thumbUrl}" alt="${this.escapeHtml(photo.filename)}" style="max-width:150px;border-radius:6px;display:block;margin:0 auto" />` +
            `<div style="margin-top:4px;font-size:13px">${this.escapeHtml(photo.filename)}</div>` +
            (photo.date_taken ? `<div style="font-size:11px;opacity:0.7">${this.escapeHtml(photo.date_taken)}</div>` : '') +
            `<div style="display:flex;align-items:center;justify-content:center;gap:4px;margin-top:2px;font-size:11px">` +
            (photo.category ? `<span style="background:var(--mat-sys-primary-container,#e3e8ff);color:var(--mat-sys-on-primary-container,#1a1c2e);padding:1px 6px;border-radius:10px;font-size:10px">${this.escapeHtml(this.translateCategory(photo.category))}</span>` : '') +
            `<span style="opacity:0.7">${scoreLabel}</span>` +
            `</div>` +
            `</div>`,
            { maxWidth: 200, minWidth: 160 },
          );

          marker.on('popupopen', () => {
            const popup = marker.getPopup();
            const el = popup?.getElement()?.querySelector('[data-photo-path]') as HTMLElement | null;
            el?.addEventListener('click', () => {
              this.router.navigate(['/photo'], { queryParams: { path: photo.path }, state: { photoOrigin: 'in-app' } });
            });
          });

          marker.addTo(this.markersLayer);
        }
      }
    } catch (err) {
      // A superseded request's failure says nothing about the map on screen.
      if (requestId === this.loadMarkersRequestId && !this.loadErrorDismissed) this.loadError.set(true);
      console.error('Failed to load map data', err);
    } finally {
      if (requestId === this.loadMarkersRequestId) {
        this.loading.set(false);
      }
    }
  }
}
