/**
 * @generated SignedSource<<5528cbfa3888fb9ccb0a0f159a02d082>>
 * @lightSyntaxTransform
 * @nogrep
 */

/* tslint:disable */
/* eslint-disable */
// @ts-nocheck

import { ConcreteRequest, Mutation } from 'relay-runtime';
export type ClearPointsInVideoInput = {
  sessionId: string;
};
export type SAM3ModelClearPointsInVideoMutation$variables = {
  input: ClearPointsInVideoInput;
};
export type SAM3ModelClearPointsInVideoMutation$data = {
  readonly clearPointsInVideo: {
    readonly success: boolean;
  };
};
export type SAM3ModelClearPointsInVideoMutation = {
  response: SAM3ModelClearPointsInVideoMutation$data;
  variables: SAM3ModelClearPointsInVideoMutation$variables;
};

const node: ConcreteRequest = (function(){
var v0 = [
  {
    "defaultValue": null,
    "kind": "LocalArgument",
    "name": "input"
  }
],
v1 = [
  {
    "alias": null,
    "args": [
      {
        "kind": "Variable",
        "name": "input",
        "variableName": "input"
      }
    ],
    "concreteType": "ClearPointsInVideo",
    "kind": "LinkedField",
    "name": "clearPointsInVideo",
    "plural": false,
    "selections": [
      {
        "alias": null,
        "args": null,
        "kind": "ScalarField",
        "name": "success",
        "storageKey": null
      }
    ],
    "storageKey": null
  }
];
return {
  "fragment": {
    "argumentDefinitions": (v0/*: any*/),
    "kind": "Fragment",
    "metadata": null,
    "name": "SAM3ModelClearPointsInVideoMutation",
    "selections": (v1/*: any*/),
    "type": "Mutation",
    "abstractKey": null
  },
  "kind": "Request",
  "operation": {
    "argumentDefinitions": (v0/*: any*/),
    "kind": "Operation",
    "name": "SAM3ModelClearPointsInVideoMutation",
    "selections": (v1/*: any*/)
  },
  "params": {
    "cacheID": "476bdd911fd1c7b33787bacb2bbb6937",
    "id": null,
    "metadata": {},
    "name": "SAM3ModelClearPointsInVideoMutation",
    "operationKind": "mutation",
    "text": "mutation SAM3ModelClearPointsInVideoMutation(\n  $input: ClearPointsInVideoInput!\n) {\n  clearPointsInVideo(input: $input) {\n    success\n  }\n}\n"
  }
};
})();

(node as any).hash = "33b4a8649bcff7ddf39c2257bf89da1e";

export default node;
