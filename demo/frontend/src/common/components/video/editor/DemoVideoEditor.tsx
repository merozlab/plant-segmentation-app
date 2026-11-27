/**
 * Copyright (c) Meta Platforms, Inc. and affiliates.
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */
import TrackletsAnnotation from '@/common/components/annotations/TrackletsAnnotation';
import useCloseSessionBeforeUnload from '@/common/components/session/useCloseSessionBeforeUnload';
import MessagesSnackbar from '@/common/components/snackbar/MessagesSnackbar';
import useMessagesSnackbar from '@/common/components/snackbar/useDemoMessagesSnackbar';
import { CENTERLINE_TOOLBAR_INDEX, OBJECT_TOOLBAR_INDEX, LENGTH_SCALE_TOOLBAR_INDEX } from '@/common/components/toolbar/ToolbarConfig';
import useToolbarTabs from '@/common/components/toolbar/useToolbarTabs';
import VideoFilmstripWithPlayback from '@/common/components/video/VideoFilmstripWithPlayback';
import {
  FrameUpdateEvent,
  RenderingErrorEvent,
  SessionStartedEvent,
  SessionStartFailedEvent,
  TrackletsEvent,
} from '@/common/components/video/VideoWorkerBridge';
import VideoEditor from '@/common/components/video/editor/VideoEditor';
import useResetDemoEditor from '@/common/components/video/editor/useResetEditor';
import useVideo from '@/common/components/video/editor/useVideo';
import InteractionLayer from '@/common/components/video/layers/InteractionLayer';
import { PointsLayer } from '@/common/components/video/layers/PointsLayer';
import { LengthScaleLayer } from '@/common/components/lengthscale/LengthScaleLayer';
// import { BasePointsLayer } from '@/common/components/video/layers/BasePointsLayer';
import LoadingStateScreen from '@/common/loading/LoadingStateScreen';
import useScreenSize from '@/common/screen/useScreenSize';
import ToggleEffectsButton from '@/common/components/button/ToggleEffectsButton';
import ActionButton from '@/common/components/button/ActionButton';
import { ZoomIn, ZoomOut, Reset } from '@carbon/icons-react';
import { SegmentationPoint } from '@/common/tracker/Tracker';
import { type ErrorObject } from 'serialize-error';
// import { TransformWrapper, useTransformEffect } from "react-zoom-pan-pinch";
import { TransformWrapper } from 'react-zoom-pan-pinch';
import React from "react";
// import { VIDEO_API_ENDPOINT } from '@/demo/DemoConfig';
// import { centerlinesAtom } from '@/demo/atoms';
import { CenterlineLayer } from '@/common/components/video/layers/CenterlineLayer';

import {
  activeTrackletObjectIdAtom,
  frameIndexAtom,
  isAddObjectEnabledAtom,
  isLengthScaleEnabledAtom,
  isPlayingAtom,
  isVideoLoadingAtom,
  pointsAtom,
  LengthScalePoint,
  lengthScaleStartPointAtom,
  lengthScaleEndPointAtom,
  // basePointsAtom,
  sessionAtom,
  streamingStateAtom,
  trackletObjectsAtom,
  VideoData,
  hasEditedMasksAfterPropagationAtom,
} from '@/demo/atoms';
import useSettingsContext from '@/settings/useSettingsContext';
import { color, spacing } from '@/theme/tokens.stylex';
import stylex from '@stylexjs/stylex';
import { useAtom, useAtomValue, useSetAtom } from 'jotai';
import { useState, useEffect } from 'react';


const styles = stylex.create({
  container: {
    display: 'flex',
    flexDirection: 'column',
    overflow: 'auto',
    width: '100%',
    height: '100%', // Ensure this container has full height
    borderColor: color['gray-800'],
    backgroundColor: color['gray-800'],
    borderWidth: 8,
    borderRadius: 12,
    '@media screen and (max-width: 768px)': {
      // on mobile, we want to grow the editor container so that the editor
      // fills the remaining vertical space between the navbar and bottom
      // of the page
      flexGrow: 1,
      borderWidth: 0,
      borderRadius: 0,
      paddingBottom: spacing[4],
    },
  },
  loadingScreenWrapper: {
    position: 'absolute',
    top: 0,
    left: 0,
    width: '100%',
    height: '100%',
    background: 'white',
    overflow: 'hidden',
    overflowY: 'auto',
    zIndex: 999,
  },
});

type Props = {
  video: VideoData;
};

export default function DemoVideoEditor({ video: inputVideo }: Props) {
  const { settings } = useSettingsContext();
  const video = useVideo();

  const [isSessionStartFailed, setIsSessionStartFailed] =
    useState<boolean>(false);
  const [sessionStartError, setSessionStartError] = useState<string | null>(
    null,
  );

  const [session, setSession] = useAtom(sessionAtom);

  const [activeTrackletId, setActiveTrackletObjectId] = useAtom(
    activeTrackletObjectIdAtom,
  );
  // const [trackletObjects, setTrackletObjects] = useAtom(trackletObjectsAtom);
  const [, setTrackletObjects] = useAtom(trackletObjectsAtom);

  const setFrameIndex = useSetAtom(frameIndexAtom);
  const points = useAtomValue(pointsAtom);
  const [lengthScaleStartPoint, setLengthScaleStartPoint] = useAtom(lengthScaleStartPointAtom);
  const [lengthScaleEndPoint, setLengthScaleEndPoint] = useAtom(lengthScaleEndPointAtom);
  const isLengthScaleEnabled = useAtomValue(isLengthScaleEnabledAtom);
  // const [basePoints, setBasePoints] = useAtom(basePointsAtom);
  // Cache of computed centerlines per object per frame
  const isAddObjectEnabled = useAtomValue(isAddObjectEnabledAtom);
  const streamingState = useAtomValue(streamingStateAtom);
  const isPlaying = useAtomValue(isPlayingAtom);
  const isVideoLoading = useAtomValue(isVideoLoadingAtom);
  const [renderingError, setRenderingError] = useState<ErrorObject | null>(null);
  // True while a point click is waiting on the server, used to show a loading
  // cursor over the interaction area (the first click can be slow).
  const [isPointPending, setIsPointPending] = useState<boolean>(false);
  // const setCenterlinesMap = useSetAtom(centerlinesAtom);
  const { isMobile } = useScreenSize();
  const [tabIndex] = useToolbarTabs();
  const { enqueueMessage } = useMessagesSnackbar();
  const setHasEditedMasksAfterPropagation = useSetAtom(hasEditedMasksAfterPropagationAtom);

  useCloseSessionBeforeUnload();

  const { resetEditor, resetSession } = useResetDemoEditor();
  useEffect(() => {
    resetEditor();
  }, [inputVideo, resetEditor]);

  const handleClearCacheAndReload = async () => {
    try {
      // Clear all caches
      if ('caches' in window) {
        const cacheNames = await caches.keys();
        await Promise.all(cacheNames.map(cacheName => caches.delete(cacheName)));
      }

      // Clear localStorage
      localStorage.clear();

      // Clear sessionStorage
      sessionStorage.clear();

      // Clear any IndexedDB databases (used by Relay and other libraries)
      if ('indexedDB' in window) {
        const databases = await window.indexedDB.databases();
        databases.forEach(db => {
          if (db.name) {
            window.indexedDB.deleteDatabase(db.name);
          }
        });
      }

      // Clear all cookies
      document.cookie.split(';').forEach(cookie => {
        const name = cookie.split('=')[0].trim();
        document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 UTC; path=/;`;
      });
    } catch (error) {
      console.error('Error clearing cache:', error);
    } finally {
      // Do a hard reload to the homepage - this completely restarts the app
      // and clears all in-memory state (React, Jotai atoms, etc.)
      window.location.href = '/';
    }
  };

  useEffect(() => {
    function onFrameUpdate(event: FrameUpdateEvent) {
      setFrameIndex(event.index);
    }

    // Listen to frame updates to fetch the frame index in the main thread,
    // which is then used downstream to render points per frame.
    video?.addEventListener('frameUpdate', onFrameUpdate);

    function onSessionStarted(event: SessionStartedEvent) {
      setSession({ id: event.sessionId, ranPropagation: false });
    }

    video?.addEventListener('sessionStarted', onSessionStarted);

    function onSessionStartFailed(event: SessionStartFailedEvent) {
      setIsSessionStartFailed(true);
      if (event.error) {
        setSessionStartError(event.error);
      }
    }

    video?.addEventListener('sessionStartFailed', onSessionStartFailed);

    function onTrackletsUpdated(event: TrackletsEvent) {
      const tracklets = event.tracklets;
      if (tracklets.length === 0) {
        resetSession();
      }
      setTrackletObjects(tracklets);
    }

    video?.addEventListener('trackletsUpdated', onTrackletsUpdated);

    function onRenderingError(event: RenderingErrorEvent) {
      setRenderingError(event.error);
    }

    video?.addEventListener('renderingError', onRenderingError);

    video?.initializeTracker('SAM 3', {
      inferenceEndpoint: settings.inferenceAPIEndpoint,
    });

    video?.startSession(inputVideo.path);

    return () => {
      video?.closeSession();
      video?.removeEventListener('frameUpdate', onFrameUpdate);
      video?.removeEventListener('sessionStarted', onSessionStarted);
      video?.removeEventListener('sessionStartFailed', onSessionStartFailed);
      video?.removeEventListener('trackletsUpdated', onTrackletsUpdated);
      video?.removeEventListener('renderingError', onRenderingError);
    };
  }, [
    setFrameIndex,
    setSession,
    setTrackletObjects,
    resetSession,
    inputVideo,
    video,
    settings.inferenceAPIEndpoint,
    settings.videoAPIEndpoint,
  ]);

  async function handleOptimisticPointUpdate(newPoints: SegmentationPoint[]) {
    if (session == null) {
      return;
    }

    async function createActiveTracklet() {
      if (!isAddObjectEnabled || newPoints.length === 0) {
        return;
      }
      const tracklet = await video?.createTracklet();
      if (tracklet != null && newPoints.length > 0) {
        setActiveTrackletObjectId(tracklet.id);
        await video?.updatePoints(tracklet.id, [
          newPoints[newPoints.length - 1],
        ]);
      }
    }

    // Kick off the server request. Show a loading cursor until it resolves —
    // the first click is slow (model warm-up / kernel autotune on first use)
    // and an unchanged cursor makes the app feel frozen.
    setIsPointPending(true);
    const request =
      activeTrackletId != null
        ? video?.updatePoints(activeTrackletId, newPoints)
        : createActiveTracklet();

    // If propagation has already run and the user is adding/editing points,
    // mark that masks have been edited after propagation
    if (session.ranPropagation) {
      setHasEditedMasksAfterPropagation(true);
    }

    enqueueMessage('pointClick');

    try {
      await request;
    } finally {
      setIsPointPending(false);
    }
  }

  async function handleAddPoint(point: SegmentationPoint) {
    if (streamingState === 'partial' || streamingState === 'requesting') {
      return;
    }
    if (isPlaying) {
      return video?.pause();
    }
    handleOptimisticPointUpdate([...points, point]);
  }

  function handleRemovePoint(point: SegmentationPoint) {
    if (
      isPlaying ||
      streamingState === 'partial' ||
      streamingState === 'requesting'
    ) {
      return;
    }

    handleOptimisticPointUpdate(points.filter(p => p !== point));
  }
  
  function handleOptimisticLengthScalePointUpdate(_point: LengthScalePoint) {
    // This function is kept for consistency but doesn't need to do anything
    // since length scale points are managed directly through atoms
    // and don't require backend communication for point updates
  }


  function handleAddLengthScalePoint(point: SegmentationPoint) {
    if (!isLengthScaleEnabled) {
      return;
    }
    if (streamingState === 'partial' || streamingState === 'requesting') {
      return;
    }
    if (isPlaying) {
      video?.pause();
      // Continue to add the point instead of returning early
    }

    // Convert SegmentationPoint to LengthScalePoint (remove the label)
    const lengthScalePoint: LengthScalePoint = [point[0], point[1]];

    if (lengthScaleStartPoint && lengthScaleEndPoint) {
      // If both points are already set, do not add a new point
      return;
    }
    // If we already have a start point, set the end point
    if (lengthScaleStartPoint && !lengthScaleEndPoint) {
      setLengthScaleEndPoint(lengthScalePoint);
      handleOptimisticLengthScalePointUpdate(lengthScalePoint);
      return;
    }
    // If we only have the end point, set the start point
    if (lengthScaleEndPoint && !lengthScaleStartPoint) {
      setLengthScaleStartPoint(lengthScalePoint);
      handleOptimisticLengthScalePointUpdate(lengthScalePoint);
      return;
    }
    // If we have neither, set the start point
    setLengthScaleStartPoint(lengthScalePoint);
    handleOptimisticLengthScalePointUpdate(lengthScalePoint);
  }

  // Handle length scale point removal
  function handleRemoveLengthScalePoint(point: LengthScalePoint) {
    if (
      isPlaying ||
      streamingState === 'partial' ||
      streamingState === 'requesting'
    ) {
      return;
    }

    // Remove the point that matches the clicked coordinates
    if (lengthScaleStartPoint &&
      lengthScaleStartPoint[0] === point[0] &&
      lengthScaleStartPoint[1] === point[1]) {
      setLengthScaleStartPoint(null);
    } else if (lengthScaleEndPoint &&
      lengthScaleEndPoint[0] === point[0] &&
      lengthScaleEndPoint[1] === point[1]) {
      setLengthScaleEndPoint(null);
    }
  }


  const layers = (
    <>
      {tabIndex === OBJECT_TOOLBAR_INDEX && (
        <>
          <InteractionLayer
            key="interaction-layer"
            onPoint={point => handleAddPoint(point)}
            isPending={isPointPending}
          />
          <PointsLayer
            key="points-layer"
            points={points}
            onRemovePoint={handleRemovePoint}
          />
        </>
      )}
      {tabIndex === LENGTH_SCALE_TOOLBAR_INDEX && (
        <>
          <InteractionLayer
            key="length-scale-interaction-layer"
            onPoint={point => handleAddLengthScalePoint(point)}
          />
          <LengthScaleLayer
            key="length-scale-layer"
            startPoint={lengthScaleStartPoint}
            endPoint={lengthScaleEndPoint}
            onRemovePoint={handleRemoveLengthScalePoint}
          />
        </>
      )}
      {tabIndex === CENTERLINE_TOOLBAR_INDEX && (
        <>
          {/* <InteractionLayer
            key="basepoint-interaction-layer"
            onPoint={point => handleAddBasePoint(point)}
          /> */}
          {/* {basePoints && (
            <BasePointsLayer
              key="base-points-layer"
              points={basePoints}
              onRemovePoint={handleRemoveBasePoint}
            />
          )} */}
          <CenterlineLayer key="centerline-layer" />
        </>
      )}
      {!isMobile && <MessagesSnackbar key="snackbar-layer" />}
    </>
  );

  return (
    <>
      {(isVideoLoading || session === null) && !isSessionStartFailed && (
        <div {...stylex.props(styles.loadingScreenWrapper)}>
          <LoadingStateScreen
            title="Loading tracker..."
            description="This may take a few moments, you're almost there!"
          />
        </div>
      )}
      {isSessionStartFailed && (
        <div {...stylex.props(styles.loadingScreenWrapper)}>
          <LoadingStateScreen
            title={
              sessionStartError
                ? 'Unable to process video'
                : 'Did we just break the internet?'
            }
            description={
              sessionStartError ? (
                <>{sessionStartError}</>
              ) : (
                <>Uh oh, it looks like there was an issue starting a session.</>
              )
            }
            linkProps={{
              label: 'Clear cache and reload',
              onClick: handleClearCacheAndReload,
            }}
          />
        </div>
      )}
      {isMobile && renderingError != null && (
        <div {...stylex.props(styles.loadingScreenWrapper)}>
          <LoadingStateScreen
            title="Well, this is embarrassing..."
            description="This demo is not optimized for your device. Please try again on a different device with a larger screen."
            linkProps={{ to: '..', label: 'Back to homepage' }}
          />
        </div>
      )}
      <div {...stylex.props(styles.container)}>
        <TransformWrapper
          initialScale={1}
          minScale={0.5}
          maxScale={3}
        >
          {({ zoomIn, zoomOut, resetTransform }) => (
            <React.Fragment>
              <VideoEditor
                video={inputVideo}
                layers={layers}
                loading={session == null}
              >
                {/* This div contains the filmstrip/annotations AND the buttons column */}
                <div className="flex w-full">
                  {/* This div is the main content area that should be zoomable/pannable via VideoEditor's internal TransformComponent */}
                  <div className="bg-graydark-800 w-[90%]">
                    <VideoFilmstripWithPlayback />
                    <TrackletsAnnotation />
                  </div>
                  {/* This div is for controls and should NOT be part of the TransformComponent's content in VideoEditor */}
                  <div className="bg-graydark-800 w-[10%]">
                    <div className="flex flex-col items-center justify-start pt-8">
                      <ToggleEffectsButton />
                      <div className="mt-2">
                        <ActionButton
                          message="Zoom In"
                          onClick={() => {
                            zoomIn();
                            // Dispatch custom event to notify point layers
                            document.dispatchEvent(new CustomEvent('react-zoom-pan-pinch-zoom-update'));
                          }}
                          isDisabled={false}
                          icon={ZoomIn}
                        />
                      </div>
                      <div className="mt-2">
                        <ActionButton
                          message="Zoom Out"
                          onClick={() => {
                            zoomOut();
                            // Dispatch custom event to notify point layers
                            document.dispatchEvent(new CustomEvent('react-zoom-pan-pinch-zoom-update'));
                          }}
                          isDisabled={false}
                          icon={ZoomOut}
                        />
                      </div>
                      <div className="mt-2">
                        <ActionButton
                          message="Reset"
                          onClick={() => {
                            resetTransform();
                            // Dispatch custom event to notify point layers
                            document.dispatchEvent(new CustomEvent('react-zoom-pan-pinch-zoom-update'));
                          }}
                          isDisabled={false}
                          icon={Reset}
                        />
                      </div>
                    </div>
                  </div>
                </div>
              </VideoEditor>
            </React.Fragment>
          )}
        </TransformWrapper>
      </div>
    </>
  );
}

